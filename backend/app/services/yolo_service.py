"""Additive YOLO11n document element detector + Late Fusion (LayoutLMv3 + YOLO + HSV + IoU).

Lazy-loads `backend/models/yolo-doc-elements/best.pt` if `ultralytics` and weights are present.
Never crashes if `ultralytics` or `best.pt` is missing; returns `status: "model_not_ready"`.
"""
from __future__ import annotations

import importlib.util
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.core.config import ROOT_DIR
from app.models import Document
from app.services import document_service as ds
from app.services import layoutlmv3_service, pdf_service
from app.services.image_processing import detect_and_mask_colored_ink
from app.services.layout import Box, iou

log = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[2]
MODEL_PATH = BACKEND_DIR / "models" / "yolo-doc-elements" / "best.pt"
METRICS_PATH = BACKEND_DIR / "evaluation" / "yolo_doc_elements_metrics.json"
NOTEBOOK_PATH = "backend/scripts/train_yolo_doc_elements.ipynb"
TARGET_MODEL_PATH = "backend/models/yolo-doc-elements/best.pt"

_lock = threading.Lock()
_model = None
_load_error: str | None = None


def ultralytics_available() -> bool:
    return importlib.util.find_spec("ultralytics") is not None


def model_ready(model_path: Path | None = None) -> bool:
    p = model_path or MODEL_PATH
    return p.is_file() and ultralytics_available()


def load_yolo_metrics(metrics_path: Path | None = None, model_path: Path | None = None) -> dict[str, Any] | None:
    mp = model_path or MODEL_PATH
    for candidate in (metrics_path or METRICS_PATH, mp.parent / "yolo_doc_elements_metrics.json"):
        if candidate.is_file():
            try:
                return json.loads(candidate.read_text(encoding="utf-8"))
            except Exception as exc:
                log.warning("Could not read %s: %s", candidate, exc)
    return None


def get_status(model_path: Path | None = None, metrics_path: Path | None = None) -> dict[str, Any]:
    p = model_path or MODEL_PATH
    has_ultralytics = ultralytics_available()
    has_weights = p.is_file()
    return {
        "ready": has_ultralytics and has_weights,
        "weights_found": has_weights,
        "ultralytics_installed": has_ultralytics,
        "loaded": _model is not None,
        "model_path": str(p.relative_to(ROOT_DIR)).replace("\\", "/") if p.is_relative_to(ROOT_DIR) else str(p),
        "notebook_path": NOTEBOOK_PATH,
        "metrics": load_yolo_metrics(metrics_path, p),
        "error": _load_error,
    }


def _ensure_loaded(model_path: Path | None = None):  # noqa: ANN202
    global _model, _load_error
    p = model_path or MODEL_PATH
    if _model is not None:
        return _model
    with _lock:
        if _model is not None:
            return _model
        try:
            from ultralytics import YOLO

            mdl = YOLO(str(p))
            _model = mdl
            _load_error = None
        except Exception as exc:
            _load_error = f"{type(exc).__name__}: {exc}"
            raise
    return _model


def _load_page_bgr(doc: Document, page_number: int) -> np.ndarray | None:
    orig = ds.file_path(doc)
    if doc.mime_type == "application/pdf":
        pdf = pdf_service.open_pdf(orig)
        try:
            if 1 <= page_number <= pdf.page_count:
                return pdf_service.render_page(pdf[page_number - 1], dpi=150)
        finally:
            pdf.close()
    elif orig.is_file():
        return ds.load_image_bgr(orig)
    p_img = ds.processed_dir(doc.id) / f"page_{page_number}.png"
    if p_img.is_file():
        return cv2.imread(str(p_img))
    return None


def detect_document(
    doc: Document,
    *,
    conf: float = 0.25,
    iou_thresh: float = 0.45,
    model_path: Path | None = None,
) -> dict[str, Any]:
    """Run YOLO11n visual element detection across all pages of a document."""
    p = model_path or MODEL_PATH
    if not p.is_file() or not ultralytics_available():
        reason = (
            "ultralytics package is not installed in backend/.venv."
            if not ultralytics_available()
            else f"YOLO weights not found at {TARGET_MODEL_PATH}."
        )
        return {
            "status": "model_not_ready",
            "document_id": doc.id,
            "model_path": TARGET_MODEL_PATH,
            "notebook_path": NOTEBOOK_PATH,
            "ultralytics_installed": ultralytics_available(),
            "detections": [],
            "counts": {},
            "latency_ms": 0,
            "conf": conf,
            "iou": iou_thresh,
            "message": f"{reason} Train using {NOTEBOOK_PATH} on Google Colab and place best.pt at {TARGET_MODEL_PATH}.",
        }

    t0 = time.perf_counter()
    mdl = _ensure_loaded(p)
    detections: list[dict[str, Any]] = []
    counts: dict[str, int] = {}

    for pg in sorted(doc.pages, key=lambda x: x.page_number):
        bgr = _load_page_bgr(doc, pg.page_number)
        if bgr is None:
            continue
        h, w = bgr.shape[:2]
        with _lock:
            results = mdl.predict(source=bgr, conf=conf, iou=iou_thresh, device="cpu", verbose=False)
        if not results:
            continue
        res = results[0]
        for box in res.boxes:
            x1, y1, x2, y2 = box.xyxy[0].tolist()
            cls_id = int(box.cls[0])
            score = float(box.conf[0])
            label = str(mdl.names.get(cls_id, cls_id)).upper()
            counts[label] = counts.get(label, 0) + 1
            detections.append({
                "label": label,
                "confidence": round(score, 4),
                "page": pg.page_number,
                "bbox": {
                    "page": pg.page_number,
                    "x0": round(max(0.0, min(1.0, x1 / w)), 5),
                    "y0": round(max(0.0, min(1.0, y1 / h)), 5),
                    "x1": round(max(0.0, min(1.0, x2 / w)), 5),
                    "y1": round(max(0.0, min(1.0, y2 / h)), 5),
                },
            })

    latency_ms = int((time.perf_counter() - t0) * 1000)
    return {
        "status": "ok",
        "document_id": doc.id,
        "model_path": TARGET_MODEL_PATH,
        "notebook_path": NOTEBOOK_PATH,
        "ultralytics_installed": True,
        "detections": detections,
        "counts": counts,
        "latency_ms": latency_ms,
        "conf": conf,
        "iou": iou_thresh,
        "message": None,
    }


def _to_box(b: dict[str, Any]) -> Box:
    return (float(b["x0"]), float(b["y0"]), float(b["x1"]), float(b["y1"]))


def compute_overlap_warnings(
    text_entities: list[dict[str, Any]],
    visual_items: list[dict[str, Any]],
    *,
    iou_threshold: float = 0.15,
) -> list[dict[str, Any]]:
    """Flag visual boxes (YOLO stamp/signature or HSV colored ink) overlapping LayoutLMv3 text (IoU >= threshold)."""
    warnings: list[dict[str, Any]] = []
    for vis in visual_items:
        v_box = _to_box(vis["bbox"])
        v_page = int(vis["bbox"].get("page", vis.get("page", 1)))
        v_label = str(vis.get("label", "VISUAL"))
        v_source = str(vis.get("source", "yolo"))

        for ent in text_entities:
            if int(ent.get("page", 1)) != v_page:
                continue
            t_box = _to_box(ent["bbox"])
            overlap = iou(v_box, t_box)
            if overlap >= iou_threshold:
                warnings.append({
                    "page": v_page,
                    "source": v_source,
                    "visual_label": v_label,
                    "text_label": ent["label"],
                    "text": ent["text"],
                    "iou": round(overlap, 4),
                    "visual_bbox": vis["bbox"],
                    "text_bbox": ent["bbox"],
                    "message": f"{v_source.upper()} {v_label} overlaps {ent['label']} '{ent['text'][:40]}' (IoU={overlap:.2f}) — may affect OCR accuracy.",
                })
    warnings.sort(key=lambda w: -w["iou"])
    return warnings


def combine_document(
    doc: Document,
    *,
    conf: float = 0.25,
    iou_thresh: float = 0.45,
) -> dict[str, Any]:
    """Late Fusion: combine LayoutLMv3 text/tables + YOLO visual detections + HSV ink + IoU overlap warnings."""
    t0 = time.perf_counter()
    lmv3_res = layoutlmv3_service.extract_document(doc)
    yolo_res = detect_document(doc, conf=conf, iou_thresh=iou_thresh)

    hsv_boxes: list[dict[str, Any]] = []
    hsv_counts = {"blue": 0, "red": 0, "yellow": 0}
    hsv_applied = False
    max_cov = 0.0

    for pg in sorted(doc.pages, key=lambda x: x.page_number):
        meta_hsv = (pg.page_metadata or {}).get("hsv_ink")
        if meta_hsv is None:
            bgr = _load_page_bgr(doc, pg.page_number)
            if bgr is not None:
                info = detect_and_mask_colored_ink(bgr)
                meta_hsv = {
                    "applied": info["applied"],
                    "coverage_ratio": info["coverage_ratio"],
                    "counts": info["counts"],
                    "boxes": info["boxes"],
                }
        if meta_hsv:
            hsv_applied = hsv_applied or bool(meta_hsv.get("applied"))
            max_cov = max(max_cov, float(meta_hsv.get("coverage_ratio", 0.0)))
            for k, v in (meta_hsv.get("counts") or {}).items():
                if k in hsv_counts:
                    hsv_counts[k] += int(v)
            for b in meta_hsv.get("boxes") or []:
                hsv_boxes.append({
                    "color": b["color"],
                    "page": pg.page_number,
                    "bbox": {
                        "page": pg.page_number,
                        "x0": b["x0"],
                        "y0": b["y0"],
                        "x1": b["x1"],
                        "y1": b["y1"],
                    },
                })

    visual_for_iou: list[dict[str, Any]] = []
    for d in yolo_res.get("detections") or []:
        visual_for_iou.append({"source": "yolo", "label": d["label"], "page": d["page"], "bbox": d["bbox"]})
    for hb in hsv_boxes:
        visual_for_iou.append({"source": "hsv", "label": f"{hb['color'].upper()} INK", "page": hb["page"], "bbox": hb["bbox"]})

    overlap_warnings = compute_overlap_warnings(lmv3_res.get("entities") or [], visual_for_iou, iou_threshold=0.15)
    total_ms = int((time.perf_counter() - t0) * 1000)

    return {
        "document_id": doc.id,
        "latency_ms": total_ms,
        "layoutlmv3": lmv3_res,
        "yolo": yolo_res,
        "hsv": {
            "applied": hsv_applied,
            "max_coverage_ratio": round(max_cov, 5),
            "counts": hsv_counts,
            "boxes": hsv_boxes,
        },
        "overlap_warnings": overlap_warnings,
    }
