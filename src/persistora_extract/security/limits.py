"""Resource limits for untrusted input."""

from __future__ import annotations

import io
import re
import unicodedata
import warnings

from PIL import Image

from ..errors import CorruptDocument, FileTooLarge, LimitExceeded

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._ \-()]+")


def check_upload_size(size: int, max_bytes: int) -> None:
    if size > max_bytes:
        raise FileTooLarge(
            f"File is {size} bytes; the limit is {max_bytes} bytes",
            details={"size_bytes": size, "limit_bytes": max_bytes},
        )


def sanitize_filename(name: str | None) -> str:
    """Return a display-only filename. It is never used to build filesystem paths."""
    if not name:
        return "document"
    name = unicodedata.normalize("NFKC", name)
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = _SAFE_NAME.sub("_", name).strip(" .")
    return (name or "document")[:200]


def open_image_safely(data: bytes, max_pixels: int) -> Image.Image:
    """Open an image, verifying dimensions *before* decoding pixel data.

    Guards against decompression bombs: a tiny file that declares enormous dimensions.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        previous = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = max_pixels
        try:
            img = Image.open(io.BytesIO(data))
            width, height = img.size
            if width * height > max_pixels:
                raise LimitExceeded(
                    f"Image is {width}x{height} pixels; the limit is {max_pixels} pixels",
                    details={"width": width, "height": height, "limit_pixels": max_pixels},
                )
            img.load()
        except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
            raise LimitExceeded("Image exceeds the decompression limit") from exc
        except LimitExceeded:
            raise
        except Exception as exc:  # PIL raises many types for corrupt input
            raise CorruptDocument("The image could not be decoded") from exc
        finally:
            Image.MAX_IMAGE_PIXELS = previous
    return img
