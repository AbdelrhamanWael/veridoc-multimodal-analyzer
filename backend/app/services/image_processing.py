"""OpenCV preprocessing pipeline for OCR.

Strategy (analysis-driven, not blanket): measure the image first, then apply only the steps that the
measurements justify. All geometric steps (resize, perspective, rotation, deskew) are accumulated into one
3x3 homography `H` (original -> processed) so OCR boxes can be mapped back to the original frame.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import cv2
import numpy as np

from app.services.layout import Box, clamp_box

log = logging.getLogger(__name__)

TARGET_LONG_SIDE = 2000   # upscale small scans/photos to roughly this long side
MAX_LONG_SIDE = 3200      # downscale very large images (speed)
MAX_SCALE_UP = 2.5


@dataclass
class ProcessedImage:
    original: np.ndarray            # BGR, the frame that normalised coordinates refer to
    gray: np.ndarray                # enhanced grayscale (geometry corrected)
    binary: np.ndarray | None       # thresholded variant (lazily produced)
    H: np.ndarray                   # 3x3, original px -> processed px
    steps: list[str] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    prefer: str = "gray"            # variant the plan recommends first: gray | binary

    @property
    def size(self) -> tuple[int, int]:
        return self.gray.shape[1], self.gray.shape[0]

    def variant(self, name: str) -> np.ndarray:
        return self.binary if name == "binary" and self.binary is not None else self.gray


def _h3(m2x3: np.ndarray) -> np.ndarray:
    h = np.eye(3)
    h[:2, :] = m2x3
    return h


# ----------------------------------------------------------------------------- analysis
def analyze(bgr: np.ndarray) -> dict:
    """Image quality measurements that drive the preprocessing plan."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr.ndim == 3 else bgr
    h, w = gray.shape
    scale = 1000.0 / max(h, w)
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else gray
    noise = float(np.mean(np.abs(small.astype(np.int16) - cv2.medianBlur(small, 3).astype(np.int16))))
    # robust background estimate (large median) so text strokes do not bias unevenness
    bg_med = cv2.medianBlur(cv2.resize(small, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA), 21)
    unevenness = float(np.std(bg_med))
    return {
        "width": int(w), "height": int(h),
        "brightness": round(float(gray.mean()), 1),
        "contrast": round(float(gray.std()), 1),
        "sharpness": round(float(cv2.Laplacian(small, cv2.CV_64F).var()), 1),
        "noise": round(noise, 2),
        "unevenness": round(unevenness, 1),
    }


def estimate_skew(gray: np.ndarray, max_angle: float = 12.0) -> float:
    """Skew in degrees (positive = text rotated counter-clockwise) via projection-profile variance."""
    h, w = gray.shape
    s = 900.0 / max(h, w)
    small = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else gray
    _, bw = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    if cv2.countNonZero(bw) < 200:
        return 0.0
    sh, sw = bw.shape
    centre = (sw / 2, sh / 2)

    def score(a: float) -> float:
        m = cv2.getRotationMatrix2D(centre, a, 1.0)
        r = cv2.warpAffine(bw, m, (sw, sh), flags=cv2.INTER_NEAREST)
        prof = r.sum(axis=1, dtype=np.float64)
        return float(np.var(np.diff(prof)))

    coarse = np.arange(-max_angle, max_angle + 0.01, 1.0)
    best = max(coarse, key=score)
    fine = np.arange(best - 1.0, best + 1.01, 0.1)
    best = max(fine, key=score)
    return float(best)


def detect_quad(bgr: np.ndarray) -> np.ndarray | None:
    """Find a document quadrilateral (photo of a page on a surface). Returns 4x2 float32 points TL,TR,BR,BL or None."""
    h, w = bgr.shape[:2]
    s = 800.0 / max(h, w)
    small = cv2.resize(bgr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else bgr.copy()
    sh, sw = small.shape[:2]
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (7, 7), 0)
    edges = cv2.dilate(cv2.Canny(gray, 40, 120), np.ones((3, 3), np.uint8), iterations=2)
    cnts, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    img_area = sh * sw
    best, best_area = None, 0.0
    for c in sorted(cnts, key=cv2.contourArea, reverse=True)[:6]:
        area = cv2.contourArea(c)
        if area < 0.30 * img_area:
            break
        peri = cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, 0.02 * peri, True)
        if len(approx) == 4 and cv2.isContourConvex(approx) and area > best_area:
            best, best_area = approx.reshape(4, 2).astype(np.float32), area
    if best is None or best_area > 0.97 * img_area:
        return None
    # order TL, TR, BR, BL
    s_ = best.sum(axis=1)
    d_ = np.diff(best, axis=1).ravel()
    quad = np.array([best[np.argmin(s_)], best[np.argmin(d_)], best[np.argmax(s_)], best[np.argmax(d_)]], np.float32)
    # skip if it is essentially the full frame already (no perspective to fix)
    corners = np.array([[0, 0], [sw, 0], [sw, sh], [0, sh]], np.float32)
    if np.max(np.linalg.norm(quad - corners, axis=1)) < 0.04 * max(sh, sw):
        return None
    return quad / s


def orientation_degrees(gray: np.ndarray) -> tuple[int, float]:
    """Tesseract OSD: (clockwise degrees to rotate to make text upright, orientation confidence)."""
    try:
        import pytesseract

        s = 1600.0 / max(gray.shape)
        small = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else gray
        osd = pytesseract.image_to_osd(small, config="--psm 0", output_type=pytesseract.Output.DICT)
        return int(osd.get("rotate", 0)), float(osd.get("orientation_conf", 0.0))
    except Exception as exc:  # OSD needs enough text; failing is normal for sparse/blank pages
        log.debug("OSD unavailable: %s", type(exc).__name__)
        return 0, 0.0


def detect_and_mask_colored_ink(bgr: np.ndarray, *, min_area_ratio: float = 0.002) -> dict:
    """Detect blue/red stamps & ink and yellow highlighter marks via HSV inRange (Lab 1).

    Returns normalized (0..1) boxes, coverage_ratio, and a gently lightened grayscale copy
    only when colored ink exceeds `min_area_ratio` (clean B&W scans are left untouched).
    """
    if bgr.ndim == 2:
        return {"applied": False, "coverage_ratio": 0.0, "counts": {"blue": 0, "red": 0, "yellow": 0}, "boxes": [], "lightened_gray": None}

    h, w = bgr.shape[:2]
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)

    blue_mask = cv2.inRange(hsv, np.array([95, 60, 40], dtype=np.uint8), np.array([135, 255, 255], dtype=np.uint8))
    red_lo = cv2.inRange(hsv, np.array([0, 70, 40], dtype=np.uint8), np.array([10, 255, 255], dtype=np.uint8))
    red_hi = cv2.inRange(hsv, np.array([170, 70, 40], dtype=np.uint8), np.array([180, 255, 255], dtype=np.uint8))
    red_mask = cv2.bitwise_or(red_lo, red_hi)
    yellow_mask = cv2.inRange(hsv, np.array([20, 80, 140], dtype=np.uint8), np.array([38, 255, 255], dtype=np.uint8))

    masks = {"blue": blue_mask, "red": red_mask, "yellow": yellow_mask}
    combined = cv2.bitwise_or(cv2.bitwise_or(blue_mask, red_mask), yellow_mask)
    coverage = float(np.count_nonzero(combined)) / float(max(1, h * w))

    boxes: list[dict] = []
    counts = {"blue": 0, "red": 0, "yellow": 0}
    min_comp_area = max(40.0, 0.0005 * h * w)
    kernel = np.ones((5, 5), np.uint8)

    for color_name, m in masks.items():
        if np.count_nonzero(m) < min_comp_area:
            continue
        closed = cv2.morphologyEx(m, cv2.MORPH_CLOSE, kernel)
        cnts, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in cnts:
            if cv2.contourArea(c) < min_comp_area:
                continue
            x, y, bw_c, bh_c = cv2.boundingRect(c)
            counts[color_name] += 1
            boxes.append({
                "color": color_name,
                "x0": round(x / w, 5),
                "y0": round(y / h, 5),
                "x1": round((x + bw_c) / w, 5),
                "y1": round((y + bh_c) / h, 5),
            })

    if coverage < min_area_ratio or not boxes:
        return {"applied": False, "coverage_ratio": round(coverage, 5), "counts": counts, "boxes": boxes, "lightened_gray": None}

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    # Gently lift colored ink/highlighter regions toward paper white so dark text underneath stays legible
    suppress = cv2.dilate(combined, np.ones((3, 3), np.uint8), iterations=1) > 0
    lightened = gray.copy()
    lightened[suppress] = np.clip(0.35 * gray[suppress].astype(np.float32) + 0.65 * 245.0, 0, 255).astype(np.uint8)
    return {"applied": True, "coverage_ratio": round(coverage, 5), "counts": counts, "boxes": boxes, "lightened_gray": lightened}


# ----------------------------------------------------------------------------- pipeline
def preprocess(bgr: np.ndarray, *, detect_rotation: bool = True, allow_perspective: bool = True) -> ProcessedImage:
    """Run the analysis-driven pipeline. `bgr` is the original frame (not modified)."""
    if bgr.ndim == 2:
        bgr = cv2.cvtColor(bgr, cv2.COLOR_GRAY2BGR)
    metrics = analyze(bgr)
    steps: list[str] = []
    H = np.eye(3)
    img = bgr
    h, w = img.shape[:2]
    long_side = max(h, w)

    # 1. resize (OCR needs ~>= 20px x-height; small inputs are upscaled, huge ones downscaled)
    if long_side < 1600:
        f = min(MAX_SCALE_UP, TARGET_LONG_SIDE / long_side)
        img = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
        H = _h3(np.array([[f, 0, 0], [0, f, 0]], np.float64)) @ H
        steps.append(f"upscale x{f:.2f}")
    elif long_side > MAX_LONG_SIDE:
        f = MAX_LONG_SIDE / long_side
        img = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        H = _h3(np.array([[f, 0, 0], [0, f, 0]], np.float64)) @ H
        steps.append(f"downscale x{f:.2f}")

    # 2. perspective correction (only when a page quadrilateral is found)
    if allow_perspective:
        quad = detect_quad(img)
        if quad is not None:
            tl, tr, br, bl = quad
            out_w = int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl)))
            out_h = int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl)))
            if out_w > 300 and out_h > 300:
                dst = np.array([[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]], np.float32)
                P = cv2.getPerspectiveTransform(quad, dst)
                img = cv2.warpPerspective(img, P, (out_w, out_h), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))
                H = P.astype(np.float64) @ H
                steps.append("perspective correction")

    hsv_info = detect_and_mask_colored_ink(img)
    metrics["hsv_ink"] = {
        "applied": hsv_info["applied"],
        "coverage_ratio": hsv_info["coverage_ratio"],
        "counts": hsv_info["counts"],
        "boxes": hsv_info["boxes"],
    }
    if hsv_info["applied"] and hsv_info["lightened_gray"] is not None:
        gray = hsv_info["lightened_gray"]
        steps.append("HSV colored-ink suppression")
    else:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # 3. rotation correction (90 degree steps via Tesseract OSD)
    if detect_rotation:
        rot, conf = orientation_degrees(gray)
        if rot in (90, 180, 270) and conf >= 2.0:
            code = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}[rot]
            gh, gw = gray.shape
            gray = cv2.rotate(gray, code)
            if rot == 90:
                R = np.array([[0, -1, gh - 1], [1, 0, 0], [0, 0, 1]], np.float64)
            elif rot == 180:
                R = np.array([[-1, 0, gw - 1], [0, -1, gh - 1], [0, 0, 1]], np.float64)
            else:
                R = np.array([[0, 1, 0], [-1, 0, gw - 1], [0, 0, 1]], np.float64)
            H = R @ H
            steps.append(f"rotate {rot} deg (OSD conf {conf:.1f})")
            metrics["rotation"] = rot

    # 4. illumination flattening (uneven lighting / shadows)
    uneven = metrics["unevenness"] > 14
    if uneven:
        small = cv2.resize(gray, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
        k = max(21, (min(small.shape) // 6) | 1)
        bg = cv2.resize(cv2.medianBlur(small, k | 1), (gray.shape[1], gray.shape[0]), interpolation=cv2.INTER_LINEAR)
        gray = cv2.divide(gray, np.maximum(bg, 1), scale=255)
        steps.append("illumination flattening")

    # 5. denoise
    noise = metrics["noise"]
    if noise > 6:
        gray = cv2.fastNlMeansDenoising(gray, None, h=12, templateWindowSize=7, searchWindowSize=21)
        steps.append("non-local-means denoise")
    elif noise > 3:
        gray = cv2.medianBlur(gray, 3)
        steps.append("median denoise")

    # 6. contrast enhancement
    if metrics["contrast"] < 55 and not uneven:
        gray = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(gray)
        steps.append("CLAHE contrast")

    # 7. deskew
    angle = estimate_skew(gray)
    if 0.3 <= abs(angle) <= 12.0:
        gh, gw = gray.shape
        M = cv2.getRotationMatrix2D((gw / 2, gh / 2), angle, 1.0)
        cos, sin = abs(M[0, 0]), abs(M[0, 1])
        nw, nh = int(gh * sin + gw * cos), int(gh * cos + gw * sin)
        M[0, 2] += nw / 2 - gw / 2
        M[1, 2] += nh / 2 - gh / 2
        gray = cv2.warpAffine(gray, M, (nw, nh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=255)
        H = _h3(M) @ H
        steps.append(f"deskew {angle:+.1f} deg")
        metrics["skew"] = round(angle, 2)

    # 8. thresholded variant (only recommended for noisy / uneven / low-contrast input)
    block = max(15, (min(gray.shape) // 40) | 1)
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block, 12) \
        if (uneven or noise > 6) else cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    prefer = "binary" if (noise > 6 or metrics["contrast"] < 40) else "gray"
    steps.append(f"candidate variants: gray, binary ({'adaptive' if (uneven or noise > 6) else 'otsu'}); first try: {prefer}")
    return ProcessedImage(bgr, gray, binary, H, steps, metrics, prefer)


# ----------------------------------------------------------------------------- coordinates
def box_to_original(box_px: tuple[float, float, float, float], H_inv: np.ndarray, orig_w: int, orig_h: int) -> Box:
    """Map a processed-frame pixel box back to the normalised original frame (axis-aligned hull of the 4 corners)."""
    x0, y0, x1, y1 = box_px
    pts = np.array([[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]], np.float32)
    mapped = cv2.perspectiveTransform(pts, H_inv.astype(np.float64))[0]
    nx0, ny0 = mapped.min(axis=0)
    nx1, ny1 = mapped.max(axis=0)
    return clamp_box((float(nx0) / orig_w, float(ny0) / orig_h, float(nx1) / orig_w, float(ny1) / orig_h))
