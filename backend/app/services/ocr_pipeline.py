"""Page-level OCR in two real stages: prepare (OpenCV preprocessing) then recognize (OCR + variant selection).

Between the stages the grayscale/binary variants can live on disk so large PDFs do not hold every page in memory.
All boxes are returned in the ORIGINAL frame (inverse of the cumulative geometric transform)."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from app.core.config import get_settings
from app.services import image_processing as ip
from app.services.layout import PageLayout, Word, build_lines, remap_boxes
from app.services.ocr_service import OCREngine, OCRResult, get_engine

log = logging.getLogger(__name__)


def _is_junk(text: str, conf: float) -> bool:
    """Speckle noise shows up as lone punctuation / replacement characters with low confidence."""
    if "�" in text:
        return True
    return (not any(c.isalnum() for c in text)) and (conf < 70 or len(text) > 3) and text not in {"$", "%", "&", "#", "@", "-", "/", "+"}


@dataclass
class Prepared:
    page_number: int
    orig_w: int
    orig_h: int
    H: np.ndarray
    steps: list[str]
    metrics: dict
    prefer: str
    gray: np.ndarray | None = None
    binary: np.ndarray | None = None
    gray_path: Path | None = None
    bin_path: Path | None = None
    has_binary: bool = False

    def variant(self, name: str) -> np.ndarray:
        if name == "binary" and self.has_binary:
            return self.binary if self.binary is not None else cv2.imread(str(self.bin_path), cv2.IMREAD_GRAYSCALE)
        return self.gray if self.gray is not None else cv2.imread(str(self.gray_path), cv2.IMREAD_GRAYSCALE)


@dataclass
class OCRPage:
    layout: PageLayout
    processed: np.ndarray          # the variant that produced the final text (for the before/after viewer)
    meta: dict


def prepare(bgr: np.ndarray, page_number: int, *, preprocessing: str = "auto", out_dir: Path | None = None) -> Prepared:
    """`preprocessing`: 'auto' (analysis-driven) or 'off' (grayscale only). If out_dir is set, variants are written there."""
    oh, ow = bgr.shape[:2]
    if preprocessing == "off":
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        pi = ip.ProcessedImage(bgr, gray, None, np.eye(3), ["preprocessing disabled (grayscale only)"], ip.analyze(bgr))
    else:
        pi = ip.preprocess(bgr)
    prep = Prepared(page_number, ow, oh, pi.H, pi.steps, pi.metrics, pi.prefer, has_binary=pi.binary is not None)
    if out_dir is None:
        prep.gray, prep.binary = pi.gray, pi.binary
    else:
        out_dir.mkdir(parents=True, exist_ok=True)
        prep.gray_path = out_dir / f"p{page_number}_gray.png"
        cv2.imwrite(str(prep.gray_path), pi.gray)
        if pi.binary is not None:
            prep.bin_path = out_dir / f"p{page_number}_bin.png"
            cv2.imwrite(str(prep.bin_path), pi.binary)
    return prep


MAX_CONF_DROP = 3.0  # points of mean OCR confidence a retry may lose
UNREAD_INK_RETRY = 0.08  # retry with another segmentation mode when this share of the ink is outside every recognised word


def unread_ink(img: np.ndarray, words: list) -> float:
    """Share of the page's ink (connected components, by area) that lies outside every recognised word box.

    Tesseract's automatic page segmentation can silently drop a whole column (for example the right-hand grade column of a
    table); this makes that visible without needing ground truth."""
    g = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    _, bw = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    n, _, stats, cent = cv2.connectedComponentsWithStats(bw, connectivity=8)
    if n <= 1:
        return 0.0
    h, w = g.shape[:2]
    covered = np.zeros((h, w), np.uint8)
    for wd in words:
        pad = 3
        cv2.rectangle(covered, (int(wd.x0) - pad, int(wd.y0) - pad), (int(wd.x1) + pad, int(wd.y1) + pad), 1, -1)
    total = missed = 0
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        if area < 8:
            continue
        total += area
        cx, cy = int(cent[i][0]), int(cent[i][1])
        if not covered[min(max(cy, 0), h - 1), min(max(cx, 0), w - 1)]:
            missed += area
    return missed / total if total else 0.0


def recognize(prep: Prepared, *, engine: OCREngine | None = None, psm: int = 3) -> OCRPage:
    engine = engine or get_engine()
    s = get_settings()
    tried: list[dict] = []

    def run(variant: str, p: int) -> tuple[OCRResult, str]:
        res = engine.recognize(prep.variant(variant), psm=p)
        tried.append({"variant": variant, "psm": p, "mean_conf": round(res.mean_conf, 1), "words": len(res.words)})
        return res, variant

    best, best_variant = run(prep.prefer, psm)
    # OCR-in-the-loop: if the first variant reads poorly, try the other preprocessing variant and keep the better one
    if prep.has_binary and (best.mean_conf < s.ocr_low_confidence or len(best.words) < 5):
        other = "gray" if prep.prefer == "binary" else "binary"
        alt, alt_v = run(other, psm)
        if alt.quality > best.quality:
            best, best_variant = alt, alt_v
    if best.mean_conf < s.ocr_low_confidence and psm != 6:
        alt, _ = run(best_variant, 6)
        if alt.quality > best.quality * 1.05:
            best = alt

    img = prep.variant(best_variant)
    # coverage check: a confident but incomplete read (dropped column) is invisible to mean confidence
    ink = unread_ink(img, best.words)
    tried.append({"variant": best_variant, "psm": best.psm, "unread_ink": round(ink, 3)})
    if ink > UNREAD_INK_RETRY:
        base = best
        for alt_psm in (4, 6):
            if alt_psm == base.psm:
                continue
            alt, _ = run(best_variant, alt_psm)
            # keep a different segmentation only if it reads clearly more confident text (a dropped column adds words)
            # (more words alone is not enough: on photos the other modes add background-noise words, so also demand that
            # the mean confidence does not drop)
            if alt.quality > best.quality * 1.03 and alt.mean_conf >= base.mean_conf - MAX_CONF_DROP:
                best = alt
    ph, pw = img.shape[:2]
    H_inv = np.linalg.inv(prep.H)
    words: list[Word] = []
    by_group: dict[tuple, list[Word]] = {}
    for w in best.words:
        if _is_junk(w.text, w.conf):
            continue
        wd = Word(w.text, (w.x0 / pw, w.y0 / ph, w.x1 / pw, w.y1 / ph), w.conf)
        words.append(wd)
        by_group.setdefault(w.group, []).append(wd)
    lines = build_lines(words, list(by_group.values()), pw, ph)
    remap_boxes(lines, lambda b: ip.box_to_original((b[0] * pw, b[1] * ph, b[2] * pw, b[3] * ph), H_inv, prep.orig_w, prep.orig_h))
    layout = PageLayout(prep.page_number, prep.orig_w, prep.orig_h, "ocr", lines)
    meta = {"steps": prep.steps, "metrics": prep.metrics, "attempts": tried, "used_variant": best_variant, "psm": best.psm,
            "engine": best.engine, "mean_confidence": round(best.mean_conf, 1)}
    return OCRPage(layout, img, meta)


def ocr_image(bgr: np.ndarray, page_number: int, *, engine: OCREngine | None = None, preprocessing: str = "auto",
              psm: int = 3) -> OCRPage:
    """Convenience: both stages in memory (tests, evaluation)."""
    return recognize(prepare(bgr, page_number, preprocessing=preprocessing), engine=engine, psm=psm)
