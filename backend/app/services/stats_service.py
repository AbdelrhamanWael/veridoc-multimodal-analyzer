"""Dashboard and analytics, computed from stored data with database-side aggregation (no table is loaded into Python).

Definitions (also returned in `definitions` so the UI can show them):
  * range     - the selected window of `days` calendar days ending today. Documents are included by UPLOAD time (`uploaded_at`);
                assistant messages by their own `created_at`. EVERY chart on the Analytics page except the lifetime block
                follows this one range.
  * processing time - wall-clock milliseconds of a COMPLETED run. Failed or unfinished documents are counted separately
                (failures by stage) and never enter an average.
  * size      - bytes of the ORIGINAL uploaded files (not rendered images, vector indexes or the database).
  * confidence- heuristic quality indicators (strategy weight x OCR quality for fields; softmax share for classification).
                They are not accuracy and not calibrated probabilities.
  * answered / abstained / clarification - what the assistant DID. They say nothing about correctness: correctness exists only
                for labelled evaluation questions, reported under `evaluation`.
"""
from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from sqlalchemy import Integer, case, cast, func, select
from sqlalchemy.orm import Session

from app.models import ChatMessage, Document, DocumentPage, ExtractedField, utcnow

STAGES = ("preprocessing", "ocr", "classification", "extraction", "indexing")
TIME_BUCKETS = [("under 5 s", 0, 5_000), ("5-15 s", 5_000, 15_000), ("15-30 s", 15_000, 30_000), ("30-60 s", 30_000, 60_000),
                ("over 60 s", 60_000, None)]
DEFINITIONS = {
    "range": "Documents are included by upload time and assistant messages by the time they were asked. All charts follow the selected range.",
    "processing_time": "Wall-clock time of completed runs only. Failed or unfinished documents are not averaged in.",
    "size": "Bytes of the original uploaded files.",
    "confidence": "Heuristic quality indicators, not accuracy and not calibrated probabilities.",
    "assistant": "Answered, declined and clarification describe what the assistant did, not whether it was right. Correctness is only measured on labelled evaluation questions.",
}


def _pct(a: int, b: int) -> float | None:
    return round(100.0 * a / b, 1) if b else None


def _range_start(days: int):  # noqa: ANN202
    return (utcnow() - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)


def overview(db: Session, since=None) -> dict:  # noqa: ANN001
    """Counts for all documents (since=None, the lifetime view used by the sidebar) or for those uploaded since `since`."""
    cond = [Document.uploaded_at >= since] if since is not None else []
    total = db.scalar(select(func.count(Document.id)).where(*cond)) or 0
    by_status = dict(db.execute(select(Document.status, func.count()).where(*cond).group_by(Document.status)).all())
    by_cat = dict(db.execute(select(Document.document_type, func.count()).where(Document.document_type.is_not(None), *cond)
                             .group_by(Document.document_type)).all())
    now = utcnow()
    week, prev = now - timedelta(days=7), now - timedelta(days=14)
    this_w = db.scalar(select(func.count()).select_from(Document).where(Document.uploaded_at >= week)) or 0
    last_w = db.scalar(select(func.count()).select_from(Document).where(Document.uploaded_at >= prev, Document.uploaded_at < week)) or 0
    # completed runs only: a failed or interrupted run has no meaningful duration
    avg_ms = db.scalar(select(func.avg(Document.processing_ms)).where(Document.status == "completed",
                                                                      Document.processing_ms.is_not(None), *cond))
    done, failed = by_status.get("completed", 0), by_status.get("failed", 0)
    size = db.scalar(select(func.coalesce(func.sum(Document.file_size), 0)).where(*cond)) or 0
    return {
        "total": total, "completed": done, "processing": by_status.get("processing", 0) + by_status.get("uploaded", 0),
        "failed": failed, "category_count": len(by_cat), "by_category": by_cat,
        "uploads_this_week": this_w, "uploads_previous_week": last_w,
        "avg_processing_ms": int(avg_ms) if avg_ms else None,
        "success_rate": _pct(done, done + failed),
        "pages_total": db.scalar(select(func.coalesce(func.sum(Document.page_count), 0)).where(*cond)) or 0,
        "storage_bytes": size,   # kept for API compatibility: it is the size of the original uploads
        "upload_bytes": size,
    }


def _evaluation_summary() -> dict:
    """Labelled evaluation results, if the evaluation has been run. Only these files may be quoted as 'correct' numbers."""
    root = Path(__file__).resolve().parents[3] / "docs"
    out: dict = {"available": False}
    for key, name, kind in (("regression", "evaluation_results.json", "synthetic regression set (same author as the rules; not independent)"),
                            ("independent", "evaluation_independent.json", "separate evaluation set, thresholds fixed beforehand")):
        p = root / name
        if not p.exists():
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        item: dict = {"kind": kind, "generated": d.get("generated")}
        if key == "regression":
            sd = (d.get("qa") or {}).get("shipped_defaults", {}).get("hybrid_pipeline", {})
            item["qa"] = {k: sd.get(k) for k in ("answerable_questions", "accuracy", "unanswerable_questions",
                                                 "abstention_rate_on_unanswerable", "false_answers_on_unanswerable")}
            item["qa"]["free_form_questions"] = (sd.get("free_form") or {}).get("questions")
        else:
            item["qa"] = d.get("qa_summary")
            item["extraction"] = d.get("extraction_summary")
            item["classification"] = d.get("classification_summary")
            item["documents"] = d.get("documents")
        out[key] = item
        out["available"] = True
    return out


def analytics(db: Session, days: int = 30) -> dict:
    start = _range_start(days)
    in_range = Document.uploaded_at >= start

    # uploads per day (database-side GROUP BY on the date)
    per_day = dict(db.execute(select(func.date(Document.uploaded_at), func.count()).where(in_range)
                              .group_by(func.date(Document.uploaded_at))).all())
    series = [{"date": (start + timedelta(days=i)).date().isoformat(),
               "uploads": per_day.get((start + timedelta(days=i)).date().isoformat(), 0)} for i in range(days)]

    ov = overview(db, start)
    type_rows = db.execute(select(Document.document_type, Document.status, func.count()).where(in_range, Document.document_type.is_not(None))
                           .group_by(Document.document_type, Document.status)).all()
    cat_all: dict[str, int] = {}
    cat_done: dict[str, int] = {}
    for dtype, status, n in type_rows:
        cat_all[dtype] = cat_all.get(dtype, 0) + n
        if status == "completed":
            cat_done[dtype] = cat_done.get(dtype, 0) + n
    ordered = sorted(cat_all.items(), key=lambda kv: -kv[1])

    # average time per stage, completed runs only (SQLite json_extract over the stage_timings column)
    stages = []
    for st in STAGES:
        expr = func.json_extract(Document.stage_timings, f"$.{st}")
        avg, n = db.execute(select(func.avg(expr), func.count(expr)).where(in_range, Document.status == "completed")).one()
        if n:
            stages.append({"stage": st, "avg_ms": int(avg)})

    # OCR confidence histogram (scanned documents only: native text has no OCR confidence)
    bin_expr = func.min(9, cast(Document.ocr_confidence / 10, Integer))
    bins = dict(db.execute(select(bin_expr, func.count()).where(in_range, Document.ocr_confidence.is_not(None)).group_by(bin_expr)).all())
    ocr_hist = [{"range": f"{i * 10}-{i * 10 + 10}", "documents": bins.get(i, 0)} for i in range(10)]

    # processing-time distribution over completed runs
    bucket = case(*[(((Document.processing_ms >= lo) & ((Document.processing_ms < hi) if hi else True)), name) for name, lo, hi in TIME_BUCKETS],
                  else_="other")
    tb = dict(db.execute(select(bucket, func.count()).where(in_range, Document.status == "completed", Document.processing_ms.is_not(None))
                         .group_by(bucket)).all())
    time_dist = [{"range": name, "documents": tb.get(name, 0)} for name, _, _ in TIME_BUCKETS]
    pt = db.execute(select(func.min(Document.processing_ms), func.max(Document.processing_ms)).where(
        in_range, Document.status == "completed", Document.processing_ms.is_not(None))).one()

    recent = db.execute(select(Document.original_filename, Document.processing_ms, Document.text_source).where(
        in_range, Document.status == "completed", Document.processing_ms.is_not(None)).order_by(Document.uploaded_at.desc()).limit(12)).all()
    perf = [{"name": n[:22], "seconds": round(ms / 1000, 1), "source": src} for n, ms, src in recent[::-1]]

    # failures by the stage that was running when the run failed
    fails = db.execute(select(Document.processing_stage, func.count()).where(in_range, Document.status == "failed")
                       .group_by(Document.processing_stage)).all()
    failures_by_stage = [{"stage": st, "count": n} for st, n in sorted(fails, key=lambda x: -x[1])]

    # extraction coverage and quality by document type (core + table fields; open-ended entity/form_field lists are excluded)
    q = (select(Document.document_type, ExtractedField.state, func.count())
         .join(Document, Document.id == ExtractedField.document_id)
         .where(in_range, Document.status == "completed", ExtractedField.group.in_(("core", "table")))
         .group_by(Document.document_type, ExtractedField.state))
    by_type: dict[str, dict[str, int]] = {}
    for dtype, state, n in db.execute(q).all():
        by_type.setdefault(dtype or "other", {})[state] = n
    docs_by_type = dict(db.execute(select(Document.document_type, func.count()).where(in_range, Document.status == "completed")
                                   .group_by(Document.document_type)).all())
    extraction_by_type = []
    for dtype, st in sorted(by_type.items(), key=lambda kv: -sum(kv[1].values())):
        total = sum(st.values())
        found = total - st.get("missing", 0)
        extraction_by_type.append({"type": dtype, "documents": docs_by_type.get(dtype, 0), "fields": total, "found": found,
                                   "coverage": _pct(found, total), "low_quality": st.get("low_quality", 0),
                                   "ambiguous": st.get("ambiguous", 0), "corrected": st.get("corrected", 0)})
    state_rows = db.execute(select(ExtractedField.state, func.count()).join(Document, Document.id == ExtractedField.document_id)
                            .where(in_range, ExtractedField.group != "entity").group_by(ExtractedField.state)).all()
    field_states = [{"state": s, "count": n} for s, n in sorted(state_rows, key=lambda x: -x[1])]

    conf_bucket = case((ExtractedField.confidence >= 0.8, "high"), (ExtractedField.confidence >= 0.55, "medium"), else_="low")
    fc = dict(db.execute(select(conf_bucket, func.count()).join(Document, Document.id == ExtractedField.document_id)
                         .where(in_range, ExtractedField.value.is_not(None), ExtractedField.group != "entity").group_by(conf_bucket)).all())

    src = dict(db.execute(select(DocumentPage.source, func.count()).join(Document, Document.id == DocumentPage.document_id)
                          .where(in_range).group_by(DocumentPage.source)).all())

    # assistant behaviour in range (what it did, not whether it was right)
    am = (ChatMessage.role == "assistant") & (ChatMessage.created_at >= start)
    j = lambda k: func.json_extract(ChatMessage.meta, f"$.{k}")  # noqa: E731
    answered = db.scalar(select(func.count()).select_from(ChatMessage).where(am, j("answerable") == 1)) or 0
    clar = db.scalar(select(func.count()).select_from(ChatMessage).where(am, j("method") == "clarification")) or 0
    total_q = db.scalar(select(func.count()).select_from(ChatMessage).where(am)) or 0
    corrections = db.scalar(select(func.count()).select_from(ChatMessage).where(am, j("uses_correction") == 1)) or 0
    methods = db.execute(select(func.coalesce(j("method"), "none"), func.count()).where(am).group_by(j("method"))).all()
    codes = db.execute(select(j("abstain_code"), func.count()).where(am, j("abstain_code").is_not(None)).group_by(j("abstain_code"))).all()

    return {
        "range": {"days": days, "start": start.date().isoformat(), "end": utcnow().date().isoformat(), "basis": "uploaded_at"},
        "definitions": DEFINITIONS,
        "totals": ov, "lifetime": overview(db),
        "uploads_over_time": series,
        "type_distribution": [{"type": k, "count": v} for k, v in ordered],
        "processed_by_category": [{"type": k, "processed": cat_done.get(k, 0), "total": v} for k, v in ordered],
        "success_vs_failure": [{"name": "Completed", "value": ov["completed"]}, {"name": "Failed", "value": ov["failed"]},
                               {"name": "In progress", "value": ov["processing"]}],
        "stage_durations": stages, "ocr_confidence_distribution": ocr_hist,
        "processing_time_distribution": time_dist,
        "processing_time_range_ms": {"min": pt[0], "max": pt[1]},
        "processing_performance": perf,
        "failures_by_stage": failures_by_stage,
        "extraction_by_type": extraction_by_type, "field_states": field_states,
        "field_confidence": [{"level": k, "count": fc.get(k, 0)} for k in ("high", "medium", "low")],
        "page_sources": [{"name": "Native text", "value": src.get("native", 0)}, {"name": "OCR", "value": src.get("ocr", 0)}],
        "assistant": {"questions": total_q, "answered": answered, "abstained": total_q - answered - clar, "clarifications": clar,
                      "uses_correction": corrections,
                      "by_method": [{"method": m, "count": n} for m, n in methods],
                      "by_abstain_code": [{"code": c, "count": n} for c, n in sorted(codes, key=lambda x: -x[1])]},
        "evaluation": _evaluation_summary(),
    }
