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

    @property
    def embed_text(self) -> str:
        return re.sub(r"[ \t]+", " ", self.text)


def chunk_pages(layouts: list[PageLayout]) -> list[Chunk]:
    chunks: list[Chunk] = []
    for lay in layouts:
        lines = [l for l in lay.lines if l.text.strip()]
        i = 0
        while i < len(lines):
            j, words = i, 0
            while j < len(lines):
                n = len(lines[j].text.split())
                if words and words + n > MAX_WORDS:
                    break
                words += n
                j += 1
                if words >= TARGET_WORDS:
                    break
            seg = lines[i:j]
            chunks.append(Chunk(
                lay.page_number, len(chunks), seg[0].index, seg[-1].index, "\n".join(l.text for l in seg),
                boxes_to_json([l.box for l in seg], lay.page_number)))
            if j >= len(lines):
                break
            i = max(i + 1, j - 1)  # one-line overlap keeps context across the boundary
    return chunks
