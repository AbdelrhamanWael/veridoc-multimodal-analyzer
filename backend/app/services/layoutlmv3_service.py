"""Additive LayoutLMv3 multimodal extraction service (FUNSD: HEADER / QUESTION / ANSWER).

Lazy-loads fine-tuned weights from `backend/models/layoutlmv3-funsd-final/`.
If weights are not present yet, returns a clean `status: "model_not_ready"` payload without crashing.
Never modifies or replaces the existing 5-stage pipeline.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

from app.core.config import ROOT_DIR
from app.models import Document
from app.services import document_service as ds
from app.services import pdf_service
from app.services.layout import PageLayout

log = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[2]
MODEL_DIR = BACKEND_DIR / "models" / "layoutlmv3-funsd-final"
METRICS_PATH = BACKEND_DIR / "evaluation" / "layoutlmv3_funsd_metrics.json"
NOTEBOOK_PATH = "backend/scripts/train_layoutlmv3_funsd.ipynb"
TARGET_MODEL_PATH = "backend/models/layoutlmv3-funsd-final/"

_ENTITY_LABELS = ("HEADER", "QUESTION", "ANSWER")

_lock = threading.Lock()
_processor = None
_model = None
_load_error: str | None = None


def scale_bbox_to_1000(box: tuple[float, float, float, float] | list[float]) -> list[int]:
    """Scale normalized (0..1) coordinates to LayoutLMv3's (0..1000) integer space."""
    coords = [int(round(max(0.0, min(1.0, float(v))) * 1000.0)) for v in box[:4]]
    x0, y0, x1, y1 = coords
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    return [x0, y0, x1, y1]


def model_ready(model_dir: Path | None = None) -> bool:
    d = model_dir or MODEL_DIR
    if not d.is_dir():
        return False
    has_config = (d / "config.json").is_file()
    has_weights = (d / "model.safetensors").is_file() or (d / "pytorch_model.bin").is_file()
    return has_config and has_weights


def load_funsd_metrics(metrics_path: Path | None = None, model_dir: Path | None = None) -> dict[str, Any] | None:
    for candidate in (metrics_path or METRICS_PATH, (model_dir or MODEL_DIR) / "layoutlmv3_funsd_metrics.json"):
        if candidate.is_file():
            try:
                return json.loads(candidate.read_text(encoding="utf-8"))
            except Exception as exc:
                log.warning("Could not read %s: %s", candidate, exc)
    return None


def get_status(model_dir: Path | None = None, metrics_path: Path | None = None) -> dict[str, Any]:
    d = model_dir or MODEL_DIR
    ready = model_ready(d)
    return {
        "ready": ready,
        "loaded": _model is not None,
        "model_dir": str(d.relative_to(ROOT_DIR)).replace("\\", "/") if d.is_relative_to(ROOT_DIR) else str(d),
        "notebook_path": NOTEBOOK_PATH,
        "metrics": load_funsd_metrics(metrics_path, d),
        "error": _load_error,
    }


def _ensure_loaded(model_dir: Path | None = None) -> tuple[Any, Any]:
    global _processor, _model, _load_error
    d = model_dir or MODEL_DIR
    if _model is not None and _processor is not None:
        return _processor, _model
    with _lock:
        if _model is not None and _processor is not None:
            return _processor, _model
        import torch
        from transformers import AutoModelForTokenClassification, AutoProcessor

        try:
            proc = AutoProcessor.from_pretrained(str(d), apply_ocr=False)
            mdl = AutoModelForTokenClassification.from_pretrained(str(d))
            mdl.eval()
            torch.set_grad_enabled(False)
            _processor, _model = proc, mdl
            _load_error = None
        except Exception as exc:
            _load_error = f"{type(exc).__name__}: {exc}"
            raise
    return _processor, _model


def _load_page_rgb(doc: Document, page_number: int) -> Image.Image | None:
    p_img = ds.processed_dir(doc.id) / f"page_{page_number}.png"
    if p_img.is_file():
        bgr = cv2.imread(str(p_img))
        if bgr is not None:
            return Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    orig = ds.file_path(doc)
    if doc.mime_type == "application/pdf":
        pdf = pdf_service.open_pdf(orig)
        try:
            if 1 <= page_number <= pdf.page_count:
                bgr = pdf_service.render_page(pdf[page_number - 1], dpi=150)
                return Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        finally:
            pdf.close()
    elif orig.is_file():
        bgr = ds.load_image_bgr(orig)
        return Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    return None


def _merge_window_predictions(
    num_words: int,
    window_word_ids: list[list[int | None]],
    window_pred_ids: list[list[int]],
    window_top_probs: list[list[float]],
    id2label: dict[int, str],
) -> list[tuple[str, float]]:
    """Deduplicate overlapping sliding-window predictions back to original word indices."""
    best_by_word: dict[int, tuple[str, float]] = {}
    for w_ids, p_ids, probs in zip(window_word_ids, window_pred_ids, window_top_probs):
        seen_in_win: set[int] = set()
        for tok_i, w_i in enumerate(w_ids):
            if w_i is None or w_i in seen_in_win:
                continue
            seen_in_win.add(w_i)
            tag = id2label.get(p_ids[tok_i], "O")
            prob = float(probs[tok_i])
            prev = best_by_word.get(w_i)
            if prev is None:
                best_by_word[w_i] = (tag, prob)
            else:
                prev_non_o = prev[0] != "O"
                cur_non_o = tag != "O"
                if (cur_non_o and not prev_non_o) or (cur_non_o == prev_non_o and prob > prev[1]):
                    best_by_word[w_i] = (tag, prob)
    return [best_by_word.get(i, ("O", 0.0)) for i in range(num_words)]


def _decode_entities(
    words: list[str],
    boxes_norm: list[tuple[float, float, float, float]],
    word_preds: list[tuple[str, float]],
    page_number: int,
) -> list[dict[str, Any]]:
    """Group BIO word predictions into contiguous HEADER / QUESTION / ANSWER entities."""
    entities: list[dict[str, Any]] = []
    cur_label: str | None = None
    cur_words: list[str] = []
    cur_boxes: list[tuple[float, float, float, float]] = []
    cur_scores: list[float] = []

    def flush() -> None:
        nonlocal cur_label, cur_words, cur_boxes, cur_scores
        if cur_label in _ENTITY_LABELS and cur_words:
            x0 = min(b[0] for b in cur_boxes)
            y0 = min(b[1] for b in cur_boxes)
            x1 = max(b[2] for b in cur_boxes)
            y1 = max(b[3] for b in cur_boxes)
            entities.append({
                "text": " ".join(cur_words),
                "label": cur_label,
                "score": round(sum(cur_scores) / len(cur_scores), 4),
                "page": page_number,
                "bbox": {
                    "page": page_number,
                    "x0": round(x0, 5),
                    "y0": round(y0, 5),
                    "x1": round(x1, 5),
                    "y1": round(y1, 5),
                },
            })
        cur_label = None
        cur_words = []
        cur_boxes = []
        cur_scores = []

    for w_text, w_box, (tag, score) in zip(words, boxes_norm, word_preds):
        if tag == "O":
            flush()
            continue
        prefix, _, ent = tag.partition("-")
        ent = ent or prefix
        if prefix == "B" or ent != cur_label:
            flush()
            cur_label = ent
        cur_words.append(w_text)
        cur_boxes.append(w_box)
        cur_scores.append(score)
    flush()
    return entities


def _same_row(a: dict[str, Any], b: dict[str, Any]) -> bool:
    ab, bb = a["bbox"], b["bbox"]
    a_yc = (ab["y0"] + ab["y1"]) / 2.0
    b_yc = (bb["y0"] + bb["y1"]) / 2.0
    a_h = max(0.008, ab["y1"] - ab["y0"])
    b_h = max(0.008, bb["y1"] - bb["y0"])
    return abs(a_yc - b_yc) <= max(0.008, 0.6 * max(a_h, b_h))


def _group_rows(items: list[tuple[int, dict[str, Any]]]) -> list[list[tuple[int, dict[str, Any]]]]:
    if not items:
        return []
    ordered = sorted(items, key=lambda x: ((x[1]["bbox"]["y0"] + x[1]["bbox"]["y1"]) / 2.0, x[1]["bbox"]["x0"]))
    rows: list[list[tuple[int, dict[str, Any]]]] = [[ordered[0]]]
    for item in ordered[1:]:
        if _same_row(rows[-1][0][1], item[1]):
            rows[-1].append(item)
        else:
            rows.append([item])
    for r in rows:
        r.sort(key=lambda x: x[1]["bbox"]["x0"])
    return rows


def _detect_tables_on_page(
    p_headers: list[dict[str, Any]],
    p_questions: list[dict[str, Any]],
    p_answers: list[dict[str, Any]],
    page: int,
) -> tuple[list[dict[str, Any]], set[int], set[int]]:
    """Detect multi-row tables (2+ QUESTION header columns with 2+ ANSWER rows below)."""
    tables: list[dict[str, Any]] = []
    used_q: set[int] = set()
    used_a: set[int] = set()

    q_rows = _group_rows(list(enumerate(p_questions)))
    for q_row in q_rows:
        if len(q_row) < 2:
            continue
        if any(qi in used_q for qi, _ in q_row):
            continue
        hdr_cols = [q for _, q in q_row]
        y_start = max(c["bbox"]["y1"] for c in hdr_cols)

        stop_ys = [h["bbox"]["y0"] for h in p_headers if h["bbox"]["y0"] > y_start - 0.005]
        for qi, q in enumerate(p_questions):
            if qi not in {idx for idx, _ in q_row} and q["bbox"]["y0"] > y_start - 0.005:
                stop_ys.append(q["bbox"]["y0"])
        y_stop = min(stop_ys) if stop_ys else 1.01

        table_left = min(c["bbox"]["x0"] for c in hdr_cols) - 0.06
        table_right = max(c["bbox"]["x1"] for c in hdr_cols) + 0.06
        cand_answers = [
            (ai, a) for ai, a in enumerate(p_answers)
            if ai not in used_a
            and y_start - 0.005 <= a["bbox"]["y0"]
            and a["bbox"]["y1"] <= y_stop + 0.005
            and a["bbox"]["x1"] >= table_left
            and a["bbox"]["x0"] <= table_right
        ]
        ans_rows = _group_rows(cand_answers)
        if len(ans_rows) < 2:
            continue

        col_centers = [((c["bbox"]["x0"] + c["bbox"]["x1"]) / 2.0, c["text"]) for c in hdr_cols]
        parsed_rows: list[dict[str, Any]] = []
        row_used_a: list[int] = []
        for a_row in ans_rows:
            cells: dict[str, dict[str, Any] | None] = {c["text"]: None for c in hdr_cols}
            for ai, a in a_row:
                ab = a["bbox"]
                a_xc = (ab["x0"] + ab["x1"]) / 2.0
                best_col = min(col_centers, key=lambda cc: abs(a_xc - cc[0]))[1]
                existing = cells[best_col]
                if existing is None:
                    cells[best_col] = {"text": a["text"], "score": a["score"], "bbox": ab}
                else:
                    eb = existing["bbox"]
                    cells[best_col] = {
                        "text": f"{existing['text']} {a['text']}",
                        "score": round((existing["score"] + a["score"]) / 2.0, 4),
                        "bbox": {
                            "page": page,
                            "x0": min(eb["x0"], ab["x0"]),
                            "y0": min(eb["y0"], ab["y0"]),
                            "x1": max(eb["x1"], ab["x1"]),
                            "y1": max(eb["y1"], ab["y1"]),
                        },
                    }
                row_used_a.append(ai)
            parsed_rows.append({"cells": cells})

        for qi, _ in q_row:
            used_q.add(qi)
        used_a.update(row_used_a)
        tables.append({
            "page": page,
            "headers": [{"text": c["text"], "score": c["score"], "bbox": c["bbox"]} for c in hdr_cols],
            "rows": parsed_rows,
        })

    return tables, used_q, used_a


def pair_entities(
    entities: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Spatially group tables and pair each remaining QUESTION with its closest ANSWER (with multi-line merging)."""
    headers: list[dict[str, Any]] = []
    pairs: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    unpaired: list[dict[str, Any]] = []

    pages = sorted({e["page"] for e in entities})
    for page in pages:
        page_ents = [e for e in entities if e["page"] == page]
        p_headers = sorted((e for e in page_ents if e["label"] == "HEADER"), key=lambda e: (e["bbox"]["y0"], e["bbox"]["x0"]))
        p_questions = sorted((e for e in page_ents if e["label"] == "QUESTION"), key=lambda e: (e["bbox"]["y0"], e["bbox"]["x0"]))
        p_answers = sorted((e for e in page_ents if e["label"] == "ANSWER"), key=lambda e: (e["bbox"]["y0"], e["bbox"]["x0"]))

        headers.extend(p_headers)
        p_tables, tbl_q, tbl_a = _detect_tables_on_page(p_headers, p_questions, p_answers, page)
        tables.extend(p_tables)

        used_answers: set[int] = set(tbl_a)
        used_questions: set[int] = set(tbl_q)

        for qi, q in enumerate(p_questions):
            if qi in used_questions:
                continue
            qb = q["bbox"]
            q_xc = (qb["x0"] + qb["x1"]) / 2.0
            q_yc = (qb["y0"] + qb["y1"]) / 2.0
            q_h = max(0.01, qb["y1"] - qb["y0"])

            best_right: tuple[float, int] | None = None
            best_below: tuple[float, int] | None = None

            for ai, a in enumerate(p_answers):
                if ai in used_answers:
                    continue
                ab = a["bbox"]
                a_xc = (ab["x0"] + ab["x1"]) / 2.0
                a_yc = (ab["y0"] + ab["y1"]) / 2.0
                a_h = max(0.01, ab["y1"] - ab["y0"])

                row_tol = max(0.025, 0.9 * max(q_h, a_h))
                if abs(a_yc - q_yc) <= row_tol and ab["x0"] >= qb["x0"] - 0.02 and a_xc > q_xc:
                    dx = max(0.0, ab["x0"] - qb["x1"])
                    score = dx + 2.0 * abs(a_yc - q_yc)
                    if best_right is None or score < best_right[0]:
                        best_right = (score, ai)
                    continue

                dy = ab["y0"] - qb["y1"]
                h_overlap = min(ab["x1"], qb["x1"]) - max(ab["x0"], qb["x0"])
                if -0.005 <= dy <= 0.08 and (h_overlap > -0.04 or abs(a_xc - q_xc) <= 0.18):
                    score = max(0.0, dy) + 0.5 * abs(a_xc - q_xc)
                    if best_below is None or score < best_below[0]:
                        best_below = (score, ai)

            chosen = best_right or best_below
            relation = "right" if best_right is not None else "below"
            if chosen is not None:
                ai = chosen[1]
                chain = [p_answers[ai]]
                used_questions.add(qi)
                used_answers.add(ai)

                # Merge consecutive vertically aligned ANSWER lines directly below `chain[-1]`
                while True:
                    prev_b = chain[-1]["bbox"]
                    nxt_match: int | None = None
                    nxt_dy = 1.0
                    for aj, cand in enumerate(p_answers):
                        if aj in used_answers:
                            continue
                        cb = cand["bbox"]
                        dy_c = cb["y0"] - prev_b["y1"]
                        if -0.005 <= dy_c <= 0.045 and abs(cb["x0"] - prev_b["x0"]) <= 0.06:
                            has_intervening_q = any(
                                q2_i != qi and q2_i not in used_questions
                                and prev_b["y0"] - 0.005 <= p_questions[q2_i]["bbox"]["y0"] <= cb["y1"]
                                for q2_i in range(len(p_questions))
                            )
                            if not has_intervening_q and dy_c < nxt_dy:
                                nxt_dy = dy_c
                                nxt_match = aj
                    if nxt_match is None:
                        break
                    chain.append(p_answers[nxt_match])
                    used_answers.add(nxt_match)

                merged_bbox = {
                    "page": page,
                    "x0": min(c["bbox"]["x0"] for c in chain),
                    "y0": min(c["bbox"]["y0"] for c in chain),
                    "x1": max(c["bbox"]["x1"] for c in chain),
                    "y1": max(c["bbox"]["y1"] for c in chain),
                }
                pairs.append({
                    "question": q["text"],
                    "answer": "\n".join(c["text"] for c in chain),
                    "question_score": q["score"],
                    "answer_score": round(sum(c["score"] for c in chain) / len(chain), 4),
                    "page": page,
                    "question_bbox": qb,
                    "answer_bbox": merged_bbox,
                    "relation": relation,
                })

        for qi, q in enumerate(p_questions):
            if qi not in used_questions:
                unpaired.append(q)
        for ai, a in enumerate(p_answers):
            if ai not in used_answers:
                unpaired.append(a)

    return headers, pairs, tables, unpaired


def extract_document(doc: Document, *, model_dir: Path | None = None) -> dict[str, Any]:
    """Run LayoutLMv3 token classification across all pages of a processed document."""
    d = model_dir or MODEL_DIR
    if not model_ready(d):
        return {
            "status": "model_not_ready",
            "document_id": doc.id,
            "model_dir": TARGET_MODEL_PATH,
            "notebook_path": NOTEBOOK_PATH,
            "entities": [],
            "headers": [],
            "pairs": [],
            "tables": [],
            "unpaired": [],
            "counts": {k: 0 for k in _ENTITY_LABELS},
            "latency_ms": 0,
            "message": f"Fine-tuned LayoutLMv3 weights were not found in {TARGET_MODEL_PATH}. Train using {NOTEBOOK_PATH} on Google Colab and extract the zip there.",
        }

    t0 = time.perf_counter()
    import torch

    proc, mdl = _ensure_loaded(d)
    id2label = {int(k): v for k, v in mdl.config.id2label.items()}

    all_entities: list[dict[str, Any]] = []
    for p in sorted(doc.pages, key=lambda x: x.page_number):
        if not p.layout:
            continue
        layout = PageLayout.from_json(p.layout)
        words_obj = layout.words
        if not words_obj:
            continue
        image = _load_page_rgb(doc, p.page_number)
        if image is None:
            continue

        words = [w.text for w in words_obj]
        boxes_norm = [w.box for w in words_obj]
        boxes_1000 = [scale_bbox_to_1000(b) for b in boxes_norm]

        encoding = proc(
            image,
            words,
            boxes=boxes_1000,
            truncation=True,
            padding="max_length",
            max_length=512,
            stride=128,
            return_overflowing_tokens=True,
            return_tensors="pt",
        )
        encoding.pop("overflow_to_sample_mapping", None)
        pv = encoding.get("pixel_values")
        if isinstance(pv, list):
            encoding["pixel_values"] = torch.stack([torch.as_tensor(x) for x in pv])
        num_windows = encoding["input_ids"].shape[0]
        window_word_ids = [encoding.word_ids(batch_index=wi) for wi in range(num_windows)]
        with _lock, torch.no_grad():
            logits = mdl(**encoding).logits
            probs_t = torch.softmax(logits, dim=-1)
            pred_ids = probs_t.argmax(dim=-1).tolist()
            top_probs = probs_t.max(dim=-1).values.tolist()

        word_preds = _merge_window_predictions(len(words), window_word_ids, pred_ids, top_probs, id2label)
        page_entities = _decode_entities(words, boxes_norm, word_preds, p.page_number)
        all_entities.extend(page_entities)

    latency_ms = int((time.perf_counter() - t0) * 1000)
    counts = {k: sum(1 for e in all_entities if e["label"] == k) for k in _ENTITY_LABELS}
    headers, pairs, tables, unpaired = pair_entities(all_entities)
    return {
        "status": "ok",
        "document_id": doc.id,
        "model_dir": TARGET_MODEL_PATH,
        "notebook_path": NOTEBOOK_PATH,
        "entities": all_entities,
        "headers": headers,
        "pairs": pairs,
        "tables": tables,
        "unpaired": unpaired,
        "counts": counts,
        "latency_ms": latency_ms,
        "message": None,
    }
