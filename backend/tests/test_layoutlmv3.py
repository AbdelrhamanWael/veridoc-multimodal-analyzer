from __future__ import annotations

import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app
from app.services import layoutlmv3_service as lmv3


def test_scale_bbox_to_1000_clamps_and_orders():
    assert lmv3.scale_bbox_to_1000((0.0, 0.25, 0.5, 1.0)) == [0, 250, 500, 1000]
    assert lmv3.scale_bbox_to_1000((-0.1, 1.2, 0.8, 0.3)) == [0, 300, 800, 1000]


def test_missing_model_graceful_status_and_extract(tmp_path):
    missing = tmp_path / "no-such-model"
    assert lmv3.model_ready(missing) is False

    status = lmv3.get_status(model_dir=missing, metrics_path=tmp_path / "no-metrics.json")
    assert status["ready"] is False
    assert status["notebook_path"] == "backend/scripts/train_layoutlmv3_funsd.ipynb"
    assert status["metrics"] is None

    fake_doc = SimpleNamespace(id="0" * 32, pages=[])
    res = lmv3.extract_document(fake_doc, model_dir=missing)
    assert res["status"] == "model_not_ready"
    assert res["entities"] == []
    assert res["counts"] == {"HEADER": 0, "QUESTION": 0, "ANSWER": 0}


def test_status_reads_funsd_metrics_when_present(tmp_path):
    metrics_file = tmp_path / "layoutlmv3_funsd_metrics.json"
    metrics_file.write_text(json.dumps({"before": {"f1": 0.05}, "after": {"f1": 0.89}}), encoding="utf-8")
    status = lmv3.get_status(model_dir=tmp_path / "missing", metrics_path=metrics_file)
    assert status["metrics"]["after"]["f1"] == 0.89


def test_decode_entities_groups_bio_tags():
    words = ["INVOICE", "Total", "Due", "$500"]
    boxes = [(0.1, 0.1, 0.3, 0.15), (0.1, 0.2, 0.2, 0.25), (0.21, 0.2, 0.3, 0.25), (0.5, 0.2, 0.6, 0.25)]
    word_ids = [None, 0, 1, 2, 3, None]
    pred_ids = [0, 1, 3, 4, 5, 0]
    probs = [1.0, 0.92, 0.88, 0.90, 0.95, 1.0]
    id2label = {0: "O", 1: "B-HEADER", 2: "I-HEADER", 3: "B-QUESTION", 4: "I-QUESTION", 5: "B-ANSWER"}

    word_preds = lmv3._merge_window_predictions(len(words), [word_ids], [pred_ids], [probs], id2label)
    entities = lmv3._decode_entities(words, boxes, word_preds, page_number=1)
    assert len(entities) == 3
    assert entities[0]["label"] == "HEADER" and entities[0]["text"] == "INVOICE"
    assert entities[1]["label"] == "QUESTION" and entities[1]["text"] == "Total Due"
    assert entities[1]["bbox"] == {"page": 1, "x0": 0.1, "y0": 0.2, "x1": 0.3, "y1": 0.25}
    assert entities[2]["label"] == "ANSWER" and entities[2]["text"] == "$500"


def test_layoutlmv3_status_endpoint():
    with TestClient(app) as client:
        r = client.get("/api/system/layoutlmv3-status")
        assert r.status_code == 200
        body = r.json()
        assert "ready" in body and "notebook_path" in body


def test_pair_entities_right_below_and_unpaired():
    entities = [
        {"text": "INVOICE", "label": "HEADER", "score": 0.95, "page": 1, "bbox": {"page": 1, "x0": 0.1, "y0": 0.05, "x1": 0.3, "y1": 0.08}},
        {"text": "Invoice #:", "label": "QUESTION", "score": 0.90, "page": 1, "bbox": {"page": 1, "x0": 0.1, "y0": 0.15, "x1": 0.25, "y1": 0.18}},
        {"text": "INV-100", "label": "ANSWER", "score": 0.92, "page": 1, "bbox": {"page": 1, "x0": 0.30, "y0": 0.15, "x1": 0.45, "y1": 0.18}},
        {"text": "Notes", "label": "QUESTION", "score": 0.88, "page": 1, "bbox": {"page": 1, "x0": 0.1, "y0": 0.25, "x1": 0.2, "y1": 0.28}},
        {"text": "Net 30", "label": "ANSWER", "score": 0.86, "page": 1, "bbox": {"page": 1, "x0": 0.1, "y0": 0.30, "x1": 0.25, "y1": 0.33}},
        {"text": "Item A", "label": "ANSWER", "score": 0.80, "page": 1, "bbox": {"page": 1, "x0": 0.1, "y0": 0.60, "x1": 0.25, "y1": 0.63}},
    ]
    headers, pairs, tables, unpaired = lmv3.pair_entities(entities)
    assert len(headers) == 1 and headers[0]["text"] == "INVOICE"
    assert tables == []
    assert len(pairs) == 2
    assert pairs[0]["question"] == "Invoice #:" and pairs[0]["answer"] == "INV-100" and pairs[0]["relation"] == "right"
    assert pairs[1]["question"] == "Notes" and pairs[1]["answer"] == "Net 30" and pairs[1]["relation"] == "below"
    assert len(unpaired) == 1 and unpaired[0]["text"] == "Item A"


def test_sliding_window_deduplication_keeps_best_word_predictions():
    id2label = {0: "O", 1: "B-QUESTION", 2: "B-ANSWER"}
    w_ids = [[None, 0, 1, 2, None], [None, 2, 3, 4, None]]
    p_ids = [[0, 1, 2, 0, 0], [0, 2, 1, 2, 0]]
    probs = [[1.0, 0.91, 0.88, 0.60, 1.0], [1.0, 0.94, 0.89, 0.93, 1.0]]
    merged = lmv3._merge_window_predictions(5, w_ids, p_ids, probs, id2label)
    assert merged == [("B-QUESTION", 0.91), ("B-ANSWER", 0.88), ("B-ANSWER", 0.94), ("B-QUESTION", 0.89), ("B-ANSWER", 0.93)]


def test_multi_line_answer_merging_for_bill_to():
    entities = [
        {"text": "Bill To:", "label": "QUESTION", "score": 0.91, "page": 1, "bbox": {"page": 1, "x0": 0.08, "y0": 0.20, "x1": 0.16, "y1": 0.22}},
        {"text": "Lotus Design Studio", "label": "ANSWER", "score": 0.94, "page": 1, "bbox": {"page": 1, "x0": 0.22, "y0": 0.20, "x1": 0.42, "y1": 0.22}},
        {"text": "450 River Road, Suite 300", "label": "ANSWER", "score": 0.89, "page": 1, "bbox": {"page": 1, "x0": 0.22, "y0": 0.23, "x1": 0.46, "y1": 0.25}},
    ]
    _, pairs, _, unpaired = lmv3.pair_entities(entities)
    assert len(pairs) == 1
    assert pairs[0]["question"] == "Bill To:"
    assert pairs[0]["answer"] == "Lotus Design Studio\n450 River Road, Suite 300"
    assert pairs[0]["answer_bbox"]["y1"] == 0.25
    assert unpaired == []


def test_multi_row_table_grouping_with_5_rows():
    entities = [
        {"text": "Description", "label": "QUESTION", "score": 0.90, "page": 1, "bbox": {"page": 1, "x0": 0.08, "y0": 0.35, "x1": 0.25, "y1": 0.37}},
        {"text": "Qty", "label": "QUESTION", "score": 0.90, "page": 1, "bbox": {"page": 1, "x0": 0.45, "y0": 0.35, "x1": 0.50, "y1": 0.37}},
        {"text": "Unit Price", "label": "QUESTION", "score": 0.90, "page": 1, "bbox": {"page": 1, "x0": 0.60, "y0": 0.35, "x1": 0.72, "y1": 0.37}},
        {"text": "Amount", "label": "QUESTION", "score": 0.90, "page": 1, "bbox": {"page": 1, "x0": 0.80, "y0": 0.35, "x1": 0.90, "y1": 0.37}},
    ]
    items = [
        ("Whiteboard 120x90 cm", "1", "$76.50", "$76.50"),
        ("Monitor arm bracket", "2", "$45.00", "$90.00"),
        ("A4 copy paper, 5 reams", "3", "$28.00", "$84.00"),
        ("Laser printer toner cartridge", "1", "$110.00", "$110.00"),
        ("Ergonomic office chair", "4", "$312.50", "$1,250.00"),
    ]
    for i, (desc, qty, up, amt) in enumerate(items):
        y0 = 0.40 + i * 0.04
        y1 = y0 + 0.02
        entities.extend([
            {"text": desc, "label": "ANSWER", "score": 0.92, "page": 1, "bbox": {"page": 1, "x0": 0.08, "y0": y0, "x1": 0.35, "y1": y1}},
            {"text": qty, "label": "ANSWER", "score": 0.95, "page": 1, "bbox": {"page": 1, "x0": 0.46, "y0": y0, "x1": 0.49, "y1": y1}},
            {"text": up, "label": "ANSWER", "score": 0.93, "page": 1, "bbox": {"page": 1, "x0": 0.61, "y0": y0, "x1": 0.70, "y1": y1}},
            {"text": amt, "label": "ANSWER", "score": 0.94, "page": 1, "bbox": {"page": 1, "x0": 0.81, "y0": y0, "x1": 0.90, "y1": y1}},
        ])
    entities.extend([
        {"text": "Subtotal", "label": "QUESTION", "score": 0.90, "page": 1, "bbox": {"page": 1, "x0": 0.60, "y0": 0.65, "x1": 0.70, "y1": 0.67}},
        {"text": "$1,610.50", "label": "ANSWER", "score": 0.95, "page": 1, "bbox": {"page": 1, "x0": 0.81, "y0": 0.65, "x1": 0.90, "y1": 0.67}},
    ])

    _, pairs, tables, unpaired = lmv3.pair_entities(entities)
    assert len(tables) == 1
    assert [h["text"] for h in tables[0]["headers"]] == ["Description", "Qty", "Unit Price", "Amount"]
    assert len(tables[0]["rows"]) == 5
    assert tables[0]["rows"][4]["cells"]["Description"]["text"] == "Ergonomic office chair"
    assert len(pairs) == 1 and pairs[0]["question"] == "Subtotal" and pairs[0]["answer"] == "$1,610.50"
    assert unpaired == []
