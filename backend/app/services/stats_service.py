"""Dashboard and analytics, computed from stored data only."""
from __future__ import annotations

from collections import Counter
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ChatMessage, Document, DocumentPage, ExtractedField, utcnow


def _pct(a: int, b: int) -> float | None:
    return round(100.0 * a / b, 1) if b else None


def overview(db: Session) -> dict:
    total = db.scalar(select(func.count(Document.id))) or 0
    by_status = dict(db.execute(select(Document.status, func.count()).group_by(Document.status)).all())
    by_cat = dict(db.execute(select(Document.document_type, func.count()).where(Document.document_type.is_not(None))
                             .group_by(Document.document_type)).all())
    week = utcnow() - timedelta(days=7)
    prev = utcnow() - timedelta(days=14)
    this_w = db.scalar(select(func.count()).where(Document.uploaded_at >= week)) or 0
    last_w = db.scalar(select(func.count()).where(Document.uploaded_at >= prev, Document.uploaded_at < week)) or 0
    avg_ms = db.scalar(select(func.avg(Document.processing_ms)).where(Document.status == "completed"))
    done = by_status.get("completed", 0)
    failed = by_status.get("failed", 0)
    return {
        "total": total, "completed": done, "processing": by_status.get("processing", 0) + by_status.get("uploaded", 0),
        "failed": failed, "category_count": len(by_cat), "by_category": by_cat,
        "uploads_this_week": this_w, "uploads_previous_week": last_w,
        "avg_processing_ms": int(avg_ms) if avg_ms else None,
        "success_rate": _pct(done, done + failed),
        "pages_total": db.scalar(select(func.coalesce(func.sum(Document.page_count), 0))) or 0,
        "storage_bytes": db.scalar(select(func.coalesce(func.sum(Document.file_size), 0))) or 0,
    }


def analytics(db: Session, days: int = 30) -> dict:
    now = utcnow()
    start = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    per_day: Counter = Counter()
    for (ts,) in db.execute(select(Document.uploaded_at).where(Document.uploaded_at >= start)).all():
        per_day[ts.date().isoformat()] += 1
    series = []
    for i in range(days):
        d = (start + timedelta(days=i)).date().isoformat()
        series.append({"date": d, "uploads": per_day.get(d, 0)})
    docs = db.execute(select(Document.status, Document.document_type, Document.processing_ms, Document.stage_timings,
                             Document.ocr_confidence, Document.text_source, Document.original_filename, Document.uploaded_at)).all()
    cat_all: Counter = Counter()
    cat_done: Counter = Counter()
    for status, dtype, *_ in docs:
        if dtype:
            cat_all[dtype] += 1
            if status == "completed":
                cat_done[dtype] += 1
    stage_sum: Counter = Counter()
    stage_n: Counter = Counter()
    for _, _, _, st, *_ in docs:
        for k, v in (st or {}).items():
            stage_sum[k] += v
            stage_n[k] += 1
    stages = [{"stage": k, "avg_ms": int(stage_sum[k] / stage_n[k])} for k in ("preprocessing", "ocr", "classification", "extraction", "indexing") if stage_n[k]]
    bins = [0] * 10
    for *_, conf, _, _, _ in [(0, 0, 0, 0, d[4], 0, 0, 0) for d in docs]:
        if conf is not None:
            bins[min(9, int(conf // 10))] += 1
    ocr_hist = [{"range": f"{i * 10}-{i * 10 + 10}", "documents": n} for i, n in enumerate(bins)]
    recent = sorted([d for d in docs if d[2]], key=lambda d: d[7], reverse=True)[:12][::-1]
    perf = [{"name": d[6][:22], "seconds": round(d[2] / 1000, 1), "source": d[5]} for d in recent]
    fconf = Counter()
    for (c,) in db.execute(select(ExtractedField.confidence).where(ExtractedField.value.is_not(None), ExtractedField.group != "entity")).all():
        fconf["high" if (c or 0) >= 0.8 else "medium" if (c or 0) >= 0.55 else "low"] += 1
    answered = Counter()
    for (m,) in db.execute(select(ChatMessage.meta).where(ChatMessage.role == "assistant")).all():
        answered["answered" if (m or {}).get("answerable") else "abstained"] += 1
    methods = Counter((m or {}).get("method", "none") for (m,) in db.execute(select(ChatMessage.meta).where(ChatMessage.role == "assistant")).all())
    ov = overview(db)
    ocr_pages = db.scalar(select(func.count()).select_from(DocumentPage).where(DocumentPage.source == "ocr")) or 0
    native_pages = db.scalar(select(func.count()).select_from(DocumentPage).where(DocumentPage.source == "native")) or 0
    return {
        "totals": ov, "uploads_over_time": series,
        "type_distribution": [{"type": k, "count": v} for k, v in sorted(cat_all.items(), key=lambda kv: -kv[1])],
        "processed_by_category": [{"type": k, "processed": cat_done.get(k, 0), "total": v} for k, v in sorted(cat_all.items(), key=lambda kv: -kv[1])],
        "success_vs_failure": [{"name": "Completed", "value": ov["completed"]}, {"name": "Failed", "value": ov["failed"]},
                               {"name": "In progress", "value": ov["processing"]}],
        "stage_durations": stages, "ocr_confidence_distribution": ocr_hist, "processing_performance": perf,
        "field_confidence": [{"level": k, "count": fconf.get(k, 0)} for k in ("high", "medium", "low")],
        "page_sources": [{"name": "Native text", "value": native_pages}, {"name": "OCR", "value": ocr_pages}],
        "assistant": {"answered": answered.get("answered", 0), "abstained": answered.get("abstained", 0),
                      "by_method": [{"method": k, "count": v} for k, v in methods.items()]},
    }
