"""Generic key-value pair detection (schema-independent), used by ``parse`` output."""

from __future__ import annotations

import re

from ..models import ParsedDocument, union_bbox

_KEY_RX = re.compile(r"^[A-Za-z][A-Za-z0-9 .#/&()'-]{0,48}$")


def _is_key(text: str) -> bool:
    text = text.strip()
    if not _KEY_RX.match(text):
        return False
    words = text.split()
    return 1 <= len(words) <= 6 and sum(ch.isdigit() for ch in text) <= 2


def find_key_values(doc: ParsedDocument, limit: int = 500) -> list[dict]:
    pairs: list[dict] = []
    for page in doc.pages:
        for line in page.lines:
            segs = line.segments()
            i = 0
            while i < len(segs):
                seg = segs[i]
                text = seg.text
                if ":" in text and not re.search(
                    r"\d:\d", text.split(":", 1)[0] + ":" + text.split(":", 1)[1][:1]
                ):
                    key, value = text.split(":", 1)
                    value = value.strip()
                    if _is_key(key):
                        if not value and i + 1 < len(segs):
                            value = segs[i + 1].text.strip()
                            bbox = segs[i + 1].bbox
                            i += 1
                        else:
                            bbox = seg.bbox
                        if value:
                            pairs.append(
                                {"key": key.strip(), "value": value, "page": page.number, "bbox": bbox}
                            )
                elif i + 1 < len(segs) and _is_key(text) and any(ch.isdigit() for ch in segs[i + 1].text):
                    nxt = segs[i + 1]
                    if not _is_key(nxt.text):
                        pairs.append(
                            {
                                "key": text.strip(),
                                "value": nxt.text.strip(),
                                "page": page.number,
                                "bbox": union_bbox([nxt.bbox]),
                            }
                        )
                        i += 1
                i += 1
                if len(pairs) >= limit:
                    return pairs
    return pairs
