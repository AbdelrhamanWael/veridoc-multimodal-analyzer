"""Line-aware chunking: keeps page numbers, line ranges and boxes so every retrieved chunk can be cited and highlighted."""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.layout import PageLayout, boxes_to_json

TARGET_WORDS = 90
MAX_WORDS = 140


@dataclass
class Chunk:
    page: int
    index: int
    line_start: int
    line_end: int
    text: str
    boxes: list[dict]
    context: str = ""  # nearest heading / table header above the chunk; embedded with it, never shown or cited as text

    @property
    def embed_text(self) -> str:
        t = re.sub(r"[ \t]+", " ", self.text)
        return f"{self.context}\n{t}" if self.context else t


TABLE_EXTRA_WORDS = 60  # a chunk may run this far past MAX_WORDS to keep a table's rows together


def _is_row(line) -> bool:  # noqa: ANN001
    """A table-like row: several cells separated by wide gaps (the layout keeps them as double spaces) or many digits."""
    t = line.text
    return ("  " in t.strip() and len(t.split()) >= 3) or (sum(c.isdigit() for c in t) >= 3 and len(t.split()) >= 3)


def _is_heading(line, med_h: float) -> bool:  # noqa: ANN001
    t = line.text.strip()
    w = t.split()
    if not 1 <= len(w) <= 8 or t.endswith((".", ",", ";")) or _is_row(line):
        return False
    return (t.isupper() and len(t) > 4) or (line.box[3] - line.box[1]) > 1.25 * med_h or bool(re.match(r"^\d+(?:\.\d+)*[.)]?\s+[A-Z]", t))


def chunk_pages(layouts: list[PageLayout]) -> list[Chunk]:
    """~90-word line-aware chunks. A chunk that starts inside a table or a section gets the nearest heading (and the table's
    header row) as embedding-only context, and a table is not cut mid-way when it fits within TABLE_EXTRA_WORDS more words, so a
    row stays attached to the labels that explain it."""
    chunks: list[Chunk] = []
    for lay in layouts:
        lines = [l for l in lay.lines if l.text.strip()]
        hs = sorted(l.box[3] - l.box[1] for l in lines) or [0.0]
        med_h = hs[len(hs) // 2]
        i = 0
        while i < len(lines):
            j, words = i, 0
            while j < len(lines):
                n = len(lines[j].text.split())
                limit = MAX_WORDS + (TABLE_EXTRA_WORDS if j > i and _is_row(lines[j - 1]) and _is_row(lines[j]) else 0)
                if words and words + n > limit:
                    break
                words += n
                j += 1
                if words >= TARGET_WORDS and not (j < len(lines) and _is_row(lines[j - 1]) and _is_row(lines[j])
                                                  and words < MAX_WORDS + TABLE_EXTRA_WORDS):
                    break
            seg = lines[i:j]
            ctx_parts: list[str] = []
            if i > 0:
                head = next((l for l in reversed(lines[:i]) if _is_heading(l, med_h)), None)
                if head is not None and head.text.strip() not in seg[0].text:
                    ctx_parts.append(head.text.strip())
                if _is_row(seg[0]) and _is_row(lines[i - 1]):  # continues a table: carry the table's first row (its header)
                    k = i - 1
                    while k > 0 and _is_row(lines[k - 1]):
                        k -= 1
                    txt = re.sub(r"[ \t]+", " ", lines[k].text.strip())
                    if txt and txt not in ctx_parts:
                        ctx_parts.append(txt)
            chunks.append(Chunk(
                lay.page_number, len(chunks), seg[0].index, seg[-1].index, "\n".join(l.text for l in seg),
                boxes_to_json([l.box for l in seg], lay.page_number), " | ".join(ctx_parts)))
            if j >= len(lines):
                break
            i = max(i + 1, j - 1)  # one-line overlap keeps context across the boundary
    return chunks
