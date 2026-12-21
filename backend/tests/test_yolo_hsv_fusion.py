from __future__ import annotations

from types import SimpleNamespace

import cv2
import numpy as np
from fastapi.testclient import TestClient

from app.main import app
from app.services import yolo_service as ys
from app.services.image_processing import detect_and_mask_colored_ink


def test_hsv_clean_bw_scan_is_untouched():
    img = np.full((400, 400, 3), 255, dtype=np.uint8)
    cv2.putText(img, "CLEAN INVOICE", (40, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (10, 10, 10), 2)
    res = detect_and_mask_colored_ink(img)
    assert res["applied"] is False
    assert res["lightened_gray"] is None
    assert res["counts"] == {"blue": 0, "red": 0, "yellow": 0}


def test_hsv_detects_blue_red_and_yellow_ink_and_lightens():
    img = np.full((400, 400, 3), 255, dtype=np.uint8)
    # BGR: blue rectangle, red rectangle, yellow highlighter rectangle
    cv2.rectangle(img, (20, 20), (140, 100), (220, 40, 20), -1)     # blue
    cv2.rectangle(img, (160, 20), (280, 100), (20, 20, 220), -1)    # red
    cv2.rectangle(img, (20, 150), (280, 210), (0, 245, 250), -1)    # yellow highlighter
    res = detect_and_mask_colored_ink(img)
    assert res["applied"] is True
    assert res["lightened_gray"] is not None
    assert res["counts"]["blue"] >= 1
    assert res["counts"]["red"] >= 1
    assert res["counts"]["yellow"] >= 1
    assert len(res["boxes"]) >= 3
    for b in res["boxes"]:
        assert 0.0 <= b["x0"] < b["x1"] <= 1.0
        assert 0.0 <= b["y0"] < b["y1"] <= 1.0


def test_yolo_missing_model_graceful_status_and_detect(tmp_path):
    missing = tmp_path / "missing" / "best.pt"
    assert ys.model_ready(missing) is False

    status = ys.get_status(model_path=missing, metrics_path=tmp_path / "no.json")
    assert status["ready"] is False
    assert status["weights_found"] is False
    assert status["notebook_path"] == "backend/scripts/train_yolo_doc_elements.ipynb"

    fake_doc = SimpleNamespace(id="0" * 32, pages=[])
    det = ys.detect_document(fake_doc, model_path=missing)
    assert det["status"] == "model_not_ready"
    assert det["detections"] == []


def test_overlap_warnings_use_iou():
    text_ents = [
        {"label": "ANSWER", "text": "$1,771.55", "page": 1, "bbox": {"page": 1, "x0": 0.50, "y0": 0.50, "x1": 0.65, "y1": 0.55}},
        {"label": "QUESTION", "text": "Name:", "page": 1, "bbox": {"page": 1, "x0": 0.10, "y0": 0.10, "x1": 0.20, "y1": 0.13}},
    ]
    visual_items = [
        {"source": "yolo", "label": "STAMP", "page": 1, "bbox": {"page": 1, "x0": 0.48, "y0": 0.49, "x1": 0.66, "y1": 0.56}},
    ]
    warnings = ys.compute_overlap_warnings(text_ents, visual_items, iou_threshold=0.15)
    assert len(warnings) == 1
    assert warnings[0]["visual_label"] == "STAMP"
    assert warnings[0]["text"] == "$1,771.55"
    assert warnings[0]["iou"] >= 0.15


def test_yolo_status_endpoint():
    with TestClient(app) as client:
        r = client.get("/api/system/yolo-status")
        assert r.status_code == 200
        body = r.json()
        assert "ready" in body and "notebook_path" in body
