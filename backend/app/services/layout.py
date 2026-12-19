"""Page layout model: words and lines with normalised boxes in the ORIGINAL document frame.

Every box is (x0, y0, x1, y1) in 0..1, relative to the page as the user sees it in the viewer.
This module is pure (no I/O) and is shared by OCR, native-PDF extraction, extraction rules and QA citations.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

Box = tuple[float, float, float, float]


@dataclass
class Word:
    text: str
    box: Box
    conf: float = 100.0  # 0-100; native PDF text is exact -> 100
    line: int = 0


@dataclass
class Line:
    index: int
    words: list[Word]
    text: str = ""
    box: Box = (0.0, 0.0, 0.0, 0.0)
    conf: float = 100.0


@dataclass
class PageLayout:
    page_number: int
    width: int
    height: int
    source: str = "ocr"
    lines: list[Line] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(l.text for l in self.lines)

    @property
    def words(self) -> list[Word]:
        return [w for l in self.lines for w in l.words]

    @property
    def mean_confidence(self) -> float | None:
        ws = self.words
        return sum(w.conf for w in ws) / len(ws) if ws else None

    def to_json(self) -> dict:
        return {
            "page": self.page_number, "width": self.width, "height": self.height, "source": self.source,
            "lines": [
                {"i": l.index, "t": l.text, "b": [round(v, 5) for v in l.box], "c": round(l.conf, 1),
                 "w": [[w.text, *[round(v, 5) for v in w.box], round(w.conf, 1)] for w in l.words]}
                for l in self.lines
            ],
        }

    @staticmethod
    def from_json(d: dict) -> "PageLayout":
        lines = []
        for ld in d.get("lines", []):
            words = [Word(w[0], (w[1], w[2], w[3], w[4]), w[5], ld["i"]) for w in ld["w"]]
            lines.append(Line(ld["i"], words, ld["t"], tuple(ld["b"]), ld.get("c", 100.0)))  # type: ignore[arg-type]
        return PageLayout(d["page"], d["width"], d["height"], d.get("source", "ocr"), lines)


# ----------------------------------------------------------------------------- geometry
def union(boxes: list[Box]) -> Box:
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def iou(a: Box, b: Box) -> float:
    ix0, iy0, ix1, iy1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def clamp_box(b: Box) -> Box:
    return tuple(min(1.0, max(0.0, v)) for v in b)  # type: ignore[return-value]


# ----------------------------------------------------------------------------- line building
CELL_GAP = 1.4  # horizontal gap (in line heights) that separates table/form cells


def split_cells(words: list[Word], width: int, height: int) -> list[list[Word]]:
    """Split a text line into cells wherever the horizontal gap is large (label | value, table columns)."""
    if not words:
        return []
    heights = sorted((w.box[3] - w.box[1]) * height for w in words)
    ref_h = max(heights[len(heights) // 2], 4.0)
    cells: list[list[Word]] = [[words[0]]]
    for prev, w in zip(words, words[1:]):
        gap = (w.box[0] - prev.box[2]) * width
        if gap > CELL_GAP * ref_h:
            cells.append([w])
        else:
            cells[-1].append(w)
    return cells


def line_cells(layout: "PageLayout", line: "Line") -> list[list[Word]]:
    return split_cells(line.words, layout.width, layout.height)


def _finalize_line(index: int, words: list[Word], width: int, height: int) -> Line:
    words = sorted(words, key=lambda w: w.box[0])
    for w in words:
        w.line = index
    text = "  ".join(" ".join(w.text for w in c) for c in split_cells(words, width, height))
    return Line(index, words, text, union([w.box for w in words]), sum(w.conf for w in words) / len(words))


def lines_from_groups(groups: list[list[Word]], width: int, height: int) -> list[Line]:
    """Groups are already in reading order (e.g. Tesseract block/paragraph/line)."""
    out: list[Line] = []
    for g in groups:
        g = [w for w in g if w.text.strip()]
        if g:
            out.append(_finalize_line(len(out), g, width, height))
    return out


def lines_from_geometry(words: list[Word], width: int, height: int) -> list[Line]:
    """Cluster words into text lines by vertical overlap, top-to-bottom, left-to-right (native PDF text)."""
    ws = sorted([w for w in words if w.text.strip()], key=lambda w: ((w.box[1] + w.box[3]) / 2, w.box[0]))
    groups: list[list[Word]] = []
    for w in ws:
        cy = (w.box[1] + w.box[3]) / 2
        h = w.box[3] - w.box[1]
        placed = False
        if groups:
            g = groups[-1]
            gcy = sum((x.box[1] + x.box[3]) / 2 for x in g) / len(g)
            gh = sum(x.box[3] - x.box[1] for x in g) / len(g)
            if abs(cy - gcy) < 0.5 * max(h, gh):
                g.append(w)
                placed = True
        if not placed:
            groups.append([w])
    return lines_from_groups(groups, width, height)


def is_multicolumn_prose(groups: list[list[Word]], width: int, height: int) -> bool:
    """True for genuine multi-column running text (long lines on both sides of a clear gutter).

    Label/value forms and tables also have gutters but their lines are short, so they are NOT prose columns and
    are better read as visual rows."""
    words = [w for g in groups for w in g]
    if len(words) < 60:
        return False
    for gx in [i / 100 for i in range(30, 71, 2)]:
        crossing = sum(1 for w in words if w.box[0] < gx < w.box[2])
        if crossing > 0.02 * len(words):
            continue
        left = sum(1 for g in groups if len(g) >= 5 and max(w.box[2] for w in g) <= gx)
        right = sum(1 for g in groups if len(g) >= 5 and min(w.box[0] for w in g) >= gx)
        if left >= 6 and right >= 6:
            return True
    return False


def build_lines(words: list[Word], groups: list[list[Word]], width: int, height: int) -> list[Line]:
    """Reading-order lines: visual rows normally; the engine's own block order for multi-column prose."""
    if is_multicolumn_prose(groups, width, height):
        return lines_from_groups(groups, width, height)
    return lines_from_geometry(words, width, height)


def remap_boxes(lines: list[Line], fn) -> None:  # noqa: ANN001
    """Apply fn(box)->box to every word (and recompute line boxes) in place."""
    for l in lines:
        for w in l.words:
            w.box = fn(w.box)
        l.box = union([w.box for w in l.words])


# ----------------------------------------------------------------------------- text -> boxes
_NORM = re.compile(r"[^0-9a-z]+")


def norm_token(s: str) -> str:
    return _NORM.sub("", s.lower())


def locate(layout: PageLayout, needle: str, *, min_ratio: float = 0.82) -> list[Box]:
    return locate_in(layout.words, needle, min_ratio=min_ratio)


def locate_in(words: list[Word], needle: str, *, min_ratio: float = 0.82) -> list[Box]:
    """Find the word run in `words` that best matches `needle`; return one box per text line it spans.

    Exact normalised token-sequence match first, then a fuzzy window match to tolerate OCR errors.
    Returns [] when nothing matches well (callers must then not claim a highlight)."""
    toks = [norm_token(t) for t in needle.split()]
    toks = [t for t in toks if t]
    if not toks or not words:
        return []
    wt = [norm_token(w.text) for w in words]
    n = len(toks)
    best: tuple[float, int, int] = (0.0, -1, -1)
    for i in range(len(words)):
        if wt[i] != toks[0] and not (len(toks[0]) > 3 and toks[0] in wt[i]):
            continue
        if wt[i:i + n] == toks:
            best = (1.0, i, i + n)
            break
    if best[1] < 0:
        target = "".join(toks)
        for size in range(max(1, n - 1), n + 2):
            for i in range(0, len(words) - size + 1):
                cand = "".join(wt[i:i + size])
                if not cand or abs(len(cand) - len(target)) > max(2, len(target) // 4):
                    continue
                r = SequenceMatcher(None, target, cand).ratio()
                if r > best[0]:
                    best = (r, i, i + size)
        if best[0] < min_ratio:
            return []
    _, s, e = best
    by_line: dict[int, list[Box]] = {}
    for w in words[s:e]:
        by_line.setdefault(w.line, []).append(w.box)
    return [union(b) for _, b in sorted(by_line.items())]


def boxes_to_json(boxes: list[Box], page: int) -> list[dict]:
    return [{"page": page, "x0": round(b[0], 5), "y0": round(b[1], 5), "x1": round(b[2], 5), "y1": round(b[3], 5)}
            for b in boxes]
