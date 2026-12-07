"""Content-based file-type detection.

Binary formats are identified only from their bytes (magic numbers and container structure);
the client-supplied filename/extension is used solely to choose between text sub-types
(CSV vs TXT) that cannot be distinguished reliably from content.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from enum import StrEnum

from ..errors import EmptyDocument, LimitExceeded, UnsupportedFileType


class FileType(StrEnum):
    PDF = "pdf"
    PNG = "png"
    JPEG = "jpeg"
    DOCX = "docx"
    XLSX = "xlsx"
    CSV = "csv"
    TXT = "txt"
    HTML = "html"


MEDIA_TYPES: dict[FileType, str] = {
    FileType.PDF: "application/pdf",
    FileType.PNG: "image/png",
    FileType.JPEG: "image/jpeg",
    FileType.DOCX: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    FileType.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    FileType.CSV: "text/csv",
    FileType.TXT: "text/plain",
    FileType.HTML: "text/html",
}

# Formats we recognise but deliberately do not support yet: give a precise error.
_KNOWN_UNSUPPORTED: list[tuple[bytes, str]] = [
    (b"GIF87a", "GIF images"),
    (b"GIF89a", "GIF images"),
    (b"II*\x00", "TIFF images"),
    (b"MM\x00*", "TIFF images"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "legacy Microsoft Office (.doc/.xls) files"),
    (b"MZ", "executables"),
    (b"\x7fELF", "executables"),
    (b"\x1f\x8b", "gzip archives"),
    (b"Rar!", "RAR archives"),
    (b"7z\xbc\xaf\x27\x1c", "7-Zip archives"),
    (b"RIFF", "RIFF media (e.g. WebP/WAV)"),
    (b"BM", "BMP images"),
]


@dataclass(frozen=True)
class Detection:
    file_type: FileType
    media_type: str
    encoding: str | None = None


def _decode_text(data: bytes) -> tuple[str, str] | None:
    if b"\x00" in data[:8192] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return None
    for enc in ("utf-8-sig", "utf-16"):
        if enc == "utf-16" and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
            continue
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    try:
        text = data.decode("cp1252")
    except UnicodeDecodeError:
        return None
    # Reject content that is mostly control characters (binary masquerading as text).
    sample = text[:4096]
    ctrl = sum(1 for ch in sample if ord(ch) < 32 and ch not in "\r\n\t\f")
    if sample and ctrl / len(sample) > 0.05:
        return None
    return text, "cp1252"


def _inspect_zip(data: bytes, max_uncompressed: int) -> FileType:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            if len(infos) > 10_000:
                raise LimitExceeded("Archive contains too many entries")
            total = sum(i.file_size for i in infos)
            if total > max_uncompressed:
                raise LimitExceeded(
                    "Archive expands beyond the configured limit (possible zip bomb)",
                    details={"uncompressed_bytes": total, "limit_bytes": max_uncompressed},
                )
            names = {i.filename for i in infos}
    except zipfile.BadZipFile as exc:
        raise UnsupportedFileType("Corrupt or unsupported ZIP container") from exc
    if "[Content_Types].xml" in names:
        if "word/document.xml" in names:
            return FileType.DOCX
        if "xl/workbook.xml" in names:
            return FileType.XLSX
        if any(n.startswith("ppt/") for n in names):
            raise UnsupportedFileType("PowerPoint files are not supported yet")
    raise UnsupportedFileType("ZIP archives are not supported; upload the documents individually")


DEFAULT_MAX_ZIP_UNCOMPRESSED = 50 * 1024 * 1024


def detect_file_type(
    data: bytes, filename: str | None = None, *, max_zip_uncompressed: int = DEFAULT_MAX_ZIP_UNCOMPRESSED
) -> Detection:
    if not data:
        raise EmptyDocument("The uploaded file is empty")
    head = data[:1024]
    if b"%PDF-" in head:
        return Detection(FileType.PDF, MEDIA_TYPES[FileType.PDF])
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return Detection(FileType.PNG, MEDIA_TYPES[FileType.PNG])
    if data.startswith(b"\xff\xd8\xff"):
        return Detection(FileType.JPEG, MEDIA_TYPES[FileType.JPEG])
    if data.startswith(b"PK\x03\x04"):
        ft = _inspect_zip(data, max_zip_uncompressed)
        return Detection(ft, MEDIA_TYPES[ft])
    for magic, label in _KNOWN_UNSUPPORTED:
        if data.startswith(magic):
            raise UnsupportedFileType(f"Unsupported file type: {label}")

    decoded = _decode_text(data)
    if decoded is None:
        raise UnsupportedFileType("Unrecognised binary file type")
    text, encoding = decoded
    lowered = text.lstrip()[:2048].lower()
    if lowered.startswith(("<!doctype html", "<html")) or "<html" in lowered or "<body" in lowered:
        return Detection(FileType.HTML, MEDIA_TYPES[FileType.HTML], encoding)
    ext = (filename or "").rsplit(".", 1)[-1].lower() if filename and "." in filename else ""
    if ext in {"csv", "tsv"}:
        return Detection(FileType.CSV, MEDIA_TYPES[FileType.CSV], encoding)
    return Detection(FileType.TXT, MEDIA_TYPES[FileType.TXT], encoding)


def decode_text(data: bytes) -> str:
    decoded = _decode_text(data)
    if decoded is None:
        raise UnsupportedFileType("File is not valid text")
    return decoded[0]
