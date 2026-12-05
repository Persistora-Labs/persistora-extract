"""Layout analysis: group positioned words into lines and recover reading order.

The approach is deliberately simple and deterministic:

1. Words are clustered into lines by vertical overlap.
2. If a page has a clear vertical gutter shared by most lines (a multi-column article
   layout), lines are split at the gutter and the columns are read left to right.
3. Otherwise lines are read top to bottom, words left to right.

Invoice-style layouts (a left address block next to a right details block on a few rows)
intentionally stay on shared lines; extractors split them using horizontal gaps.
"""

from __future__ import annotations

from statistics import median

from .models import Line, Word, union_bbox


def _center_y(w: Word) -> float:
    assert w.bbox is not None
    return (w.bbox[1] + w.bbox[3]) / 2


def _height(w: Word) -> float:
    assert w.bbox is not None
    return max(w.bbox[3] - w.bbox[1], 0.1)


def cluster_lines(words: list[Word]) -> list[list[Word]]:
    positioned = [w for w in words if w.bbox is not None and w.text.strip()]
    if not positioned:
        return []
    positioned.sort(key=lambda w: (_center_y(w), w.bbox[0]))  # type: ignore[index]
    lines: list[list[Word]] = []
    for w in positioned:
        placed = False
        cy = _center_y(w)
        # Compare with the most recent few lines (words are sorted by centre y).
        for line in reversed(lines[-3:]):
            line_cy = median(_center_y(x) for x in line)
            line_h = median(_height(x) for x in line)
            if abs(cy - line_cy) <= max(line_h, _height(w)) * 0.5:
                line.append(w)
                placed = True
                break
        if not placed:
            lines.append([w])
    for line in lines:
        line.sort(key=lambda w: w.bbox[0])  # type: ignore[index]
    lines.sort(key=lambda ln: min(_center_y(w) for w in ln))
    return lines


def _find_gutter(lines: list[list[Word]], page_width: float) -> float | None:
    """Return the x position of a prose column gutter shared by most lines, if any.

    Deliberately strict: forms and tables (short labels on the left, numbers on the right)
    must *not* be split, so both sides need several words per line and the left column
    must run close to the gutter, as justified or ragged prose does.
    """
    if page_width <= 0 or len(lines) < 10:
        return None
    lo, hi = page_width * 0.35, page_width * 0.65
    step = page_width / 200
    best: tuple[float, float] | None = None
    x = lo
    while x <= hi:
        crossing = 0
        prose_pairs = 0
        for line in lines:
            if any(w.bbox[0] < x < w.bbox[2] for w in line):  # type: ignore[index]
                crossing += 1
                continue
            left = [w for w in line if w.bbox[2] <= x]  # type: ignore[index]
            right = [w for w in line if w.bbox[0] >= x]  # type: ignore[index]
            if len(left) >= 3 and len(right) >= 3 and max(w.bbox[2] for w in left) >= x - page_width * 0.1:  # type: ignore[index]
                prose_pairs += 1
        if (
            crossing <= len(lines) * 0.05
            and prose_pairs >= 0.7 * len(lines)
            and (best is None or prose_pairs > best[1])
        ):
            best = (x, prose_pairs)
        x += step
    return best[0] if best else None


def build_lines(words: list[Word], page_width: float | None = None) -> list[Line]:
    clustered = cluster_lines(words)
    gutter = _find_gutter(clustered, page_width or 0.0) if page_width else None
    ordered: list[list[Word]]
    if gutter is not None:
        left = [[w for w in ln if w.bbox[2] <= gutter] for ln in clustered]  # type: ignore[index]
        right = [[w for w in ln if w.bbox[0] >= gutter] for ln in clustered]  # type: ignore[index]
        ordered = [ln for ln in left if ln] + [ln for ln in right if ln]
    else:
        ordered = clustered
    return [
        Line(text=" ".join(w.text for w in ln), words=ln, bbox=union_bbox([w.bbox for w in ln]))
        for ln in ordered
    ]


def text_to_lines(text: str) -> list[Line]:
    return [Line(text=ln.rstrip()) for ln in text.splitlines() if ln.strip()]
