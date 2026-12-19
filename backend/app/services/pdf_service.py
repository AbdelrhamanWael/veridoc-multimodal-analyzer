"""PDF handling with PyMuPDF: native text first, per-page OCR fallback, page rendering."""
from __future__ import annotations

import gc
import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pymupdf

from app.core.config import get_settings
from app.core.exceptions import UnsupportedFile
from app.services.layout import PageLayout, Word, build_lines, clamp_box

log = logging.getLogger(__name__)


def open_pdf(path: Path) -> pymupdf.Document:
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        gc.collect()  # PyMuPDF can keep the file handle open after a failed open (Windows would then refuse to delete it)
        raise UnsupportedFile("The PDF is corrupted or unreadable.", code="corrupted_file") from exc
    if doc.needs_pass or doc.is_encrypted:
        doc.close()
        raise UnsupportedFile("Password-protected PDFs are not supported.", code="encrypted_pdf")
    if doc.page_count == 0:
        doc.close()
        raise UnsupportedFile("The PDF has no pages.", code="empty_pdf")
    return doc


@dataclass
class NativePage:
    layout: PageLayout
    sufficient: bool
    chars: int


def native_layout(page: pymupdf.Page, page_number: int) -> NativePage:
    """Words from the PDF text layer, normalised by the displayed (rotated) page rectangle."""
    rect = page.rect
    rot = page.rotation_matrix
    raw = page.get_text("words")
    words: list[Word] = []
    by_group: dict[tuple, list[Word]] = {}
    for x0, y0, x1, y1, text, block, line, _wn in raw:
        r = pymupdf.Rect(x0, y0, x1, y1) * rot
        r.normalize()
        box = clamp_box((r.x0 / rect.width, r.y0 / rect.height, r.x1 / rect.width, r.y1 / rect.height))
        wd = Word(text, box, 100.0)
        words.append(wd)
        by_group.setdefault((block, line), []).append(wd)
    w_px, h_px = int(rect.width * 200 / 72), int(rect.height * 200 / 72)
    layout = PageLayout(page_number, w_px, h_px, "native", build_lines(words, list(by_group.values()), w_px, h_px))
    text = layout.text
    non_space = [c for c in text if not c.isspace()]
    chars = len(non_space)
    alnum_ratio = (sum(c.isalnum() for c in non_space) / chars) if chars else 0.0
    s = get_settings()
    sufficient = chars >= s.native_text_min_chars and len(words) >= 8 and alnum_ratio >= 0.5
    return NativePage(layout, sufficient, chars)


def render_page(page: pymupdf.Page, dpi: int | None = None, width: int | None = None) -> np.ndarray:
    """Render a page to a BGR array (by DPI, or scaled to a target pixel width)."""
    if width:
        zoom = width / page.rect.width
    else:
        zoom = (dpi or get_settings().ocr_dpi) / 72.0
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    return arr[:, :, ::-1].copy() if pix.n == 3 else np.repeat(arr, 3, axis=2)


def page_count(path: Path) -> int:
    doc = open_pdf(path)
    try:
        return doc.page_count
    finally:
        doc.close()
