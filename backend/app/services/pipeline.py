"""Document processing pipeline. Each stage is persisted (status + stage + timing) as it starts, so the API/frontend
report what is really happening: preprocessing -> ocr -> classification -> extraction -> indexing."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import ObjectDeletedError, StaleDataError

from app.core.config import get_settings
from app.core.exceptions import AppError, ProcessingError
from app.database.database import SessionLocal
from app.models import ChatMessage, Document, DocumentChunk, DocumentPage, ExtractedField, utcnow
from app.services import document_service as ds
from app.services import ocr_pipeline as op
from app.services import pdf_service, retrieval_service
from app.services.chunking import chunk_pages
from app.services.classification_service import classify
from app.services.embedding_service import get_embedder
from app.services.extraction_service import FieldResult, extract_fields, sections_and_keywords
from app.services.layout import PageLayout, boxes_to_json
from app.services.qa_model import get_qa
from app.services.settings_service import get_runtime
from app.services.summarizer import summarize

log = logging.getLogger(__name__)
PROCESSED_JPEG_QUALITY = 85


@dataclass
class PageWork:
    number: int
    native: pdf_service.NativePage | None = None
    prep: op.Prepared | None = None


class Cancelled(Exception):
    """The document was deleted while it was being processed."""


def _alive(db: Session, doc_id: str) -> None:
    if db.query(Document.id).filter_by(id=doc_id).first() is None:
        raise Cancelled()


def _stage(db: Session, doc: Document, stage: str) -> float:
    _alive(db, doc.id)
    doc.processing_stage = stage
    db.commit()
    return time.perf_counter()


def _done(doc: Document, stage: str, t0: float) -> None:
    timings = dict(doc.stage_timings or {})
    timings[stage] = int((time.perf_counter() - t0) * 1000)
    doc.stage_timings = timings


def clear_derived(db: Session, doc: Document) -> None:
    """Remove everything derived from the file: pages, fields (including user corrections), chunks, vector index, rendered
    images, summary, classification and the chat (its citations point at pages/fields that no longer exist). Used before
    (re)processing and after a failure, so a document is never left with a mix of old and new or partial results."""
    db.query(DocumentPage).filter_by(document_id=doc.id).delete()
    db.query(ExtractedField).filter_by(document_id=doc.id).delete()
    db.query(DocumentChunk).filter_by(document_id=doc.id).delete()
    db.query(ChatMessage).filter_by(document_id=doc.id).delete()
    db.expire(doc, ["pages", "fields", "chunks", "messages"])
    ds.remove_artifacts(doc.id, keep_upload=True)
    doc.document_type = doc.classification_confidence = doc.classification_detail = None
    doc.summary = doc.keywords = doc.text_source = doc.ocr_confidence = None
    doc.page_count = 0
    doc.stage_timings = {}
    doc.error_message = None
    db.commit()


def process_document(doc_id: str) -> None:
    """Entry point for the background worker. Never raises."""
    s = get_settings()
    with SessionLocal() as db:
        doc = db.get(Document, doc_id)
        if doc is None:
            return
        try:
            _run(db, doc, s)
        except (Cancelled, StaleDataError, ObjectDeletedError):
            # the row vanished under us (user deleted the document mid-processing): leave nothing behind
            db.rollback()
            ds.remove_artifacts(doc_id, keep_upload=False)
            log.info("processing cancelled: document deleted")
        except (ProcessingError, AppError) as exc:
            _fail(db, doc_id, getattr(exc, "message", None) or str(exc))
        except Exception as exc:  # noqa: BLE001 - never let the worker thread die
            log.exception("processing failed (%s)", type(exc).__name__)
            _fail(db, doc_id, f"Processing failed unexpectedly ({type(exc).__name__}). Try reprocessing the document.")


def _fail(db: Session, doc_id: str, message: str) -> None:
    db.rollback()
    doc = db.get(Document, doc_id)
    if doc is None:
        ds.remove_artifacts(doc_id, keep_upload=False)
        return
    stage = doc.processing_stage  # the stage that was running: kept so the failure can be attributed to it
    clear_derived(db, doc)        # earlier stages were committed one by one: drop them so nothing partial looks complete
    doc.processing_stage = stage
    doc.status = "failed"
    doc.error_message = message[:500]
    doc.processed_at = utcnow()
    db.commit()


def _run(db: Session, doc: Document, s) -> None:  # noqa: ANN001
    runtime = get_runtime(db)
    started = time.perf_counter()
    clear_derived(db, doc)
    doc.status = "processing"
    doc.attempts = (doc.attempts or 0) + 1
    doc.processing_started_at = utcnow()
    doc.processed_at = doc.processing_ms = None
    db.commit()
    path = ds.file_path(doc)
    out_dir = ds.processed_dir(doc.id)
    out_dir.mkdir(parents=True, exist_ok=True)

    # ---- stage 1: preprocessing (page analysis; OpenCV only for pages that need OCR)
    t0 = _stage(db, doc, "preprocessing")
    works: list[PageWork] = []
    if doc.mime_type == "application/pdf":
        pdf = pdf_service.open_pdf(path)
        try:
            for i in range(pdf.page_count):
                page = pdf[i]
                nat = pdf_service.native_layout(page, i + 1)
                if nat.sufficient:
                    works.append(PageWork(i + 1, native=nat))
                else:
                    bgr = pdf_service.render_page(page, s.ocr_dpi)
                    works.append(PageWork(i + 1, prep=op.prepare(bgr, i + 1, preprocessing=runtime["preprocessing"], out_dir=out_dir)))
        finally:
            pdf.close()
    else:
        bgr = ds.load_image_bgr(path)
        works.append(PageWork(1, prep=op.prepare(bgr, 1, preprocessing=runtime["preprocessing"], out_dir=out_dir)))
        del bgr
    _done(doc, "preprocessing", t0)
    db.commit()

    # ---- stage 2: OCR / native text extraction
    t0 = _stage(db, doc, "ocr")
    layouts: list[PageLayout] = []
    ocr_confs: list[float] = []
    for w in works:
        if w.native is not None:
            layout, meta, source, conf = w.native.layout, {"method": "native-text-layer", "chars": w.native.chars}, "native", None
        else:
            res = op.recognize(w.prep, psm=int(runtime["ocr_psm"]))
            layout, source, conf = res.layout, "ocr", res.meta["mean_confidence"]
            meta = res.meta
            ocr_confs += [wd.conf for wd in layout.words]
            cv2.imwrite(str(out_dir / f"page_{w.number}.png"), res.processed)
            for p in (w.prep.gray_path, w.prep.bin_path):
                if p is not None:
                    Path(p).unlink(missing_ok=True)
        layouts.append(layout)
        db.add(DocumentPage(document_id=doc.id, page_number=w.number, text=layout.text, width=layout.width, height=layout.height,
                            source=source, ocr_confidence=conf, word_count=len(layout.words), page_metadata=meta,
                            layout=layout.to_json()))
    if not any(l.words for l in layouts):
        raise ProcessingError("No readable text was found in this document (it may be blank or unreadable).")
    sources = {l.source for l in layouts}
    doc.text_source = sources.pop() if len(sources) == 1 else "mixed"
    doc.ocr_confidence = round(sum(ocr_confs) / len(ocr_confs), 1) if ocr_confs else None
    doc.page_count = len(layouts)
    _done(doc, "ocr", t0)
    db.commit()

    # ---- stage 3: classification
    t0 = _stage(db, doc, "classification")
    full_text = "\n".join(f"{l.text}" for l in layouts)
    cls = classify(full_text)
    doc.document_type, doc.classification_confidence = cls.category, cls.confidence
    doc.classification_detail = {"scores": cls.scores, "rule_scores": cls.rule_scores, "embedding_scores": cls.embed_scores,
                                 "method": cls.method, "status": cls.status, "margin": cls.margin, "confidence_kind": "heuristic"}
    _done(doc, "classification", t0)
    db.commit()

    # ---- stage 4: information extraction
    t0 = _stage(db, doc, "extraction")
    qa = get_qa() if runtime["qa_field_fallback"] else None
    fields = extract_fields(cls.category, layouts, qa=qa)
    heads, kws = sections_and_keywords(layouts)
    if heads:
        fields.append(FieldResult("sections", "Document sections", "; ".join(heads), 0.7, 1, None, "layout-heuristic", [], "entity",
                                  [{"value": h, "page": None} for h in heads], state="extracted"))
    if kws:
        fields.append(FieldResult("main_topics", "Main topics", "; ".join(kws), 0.6, None, None, "keyword-frequency", [], "entity",
                                  [{"value": k, "page": None} for k in kws], state="extracted"))
    summary, summary_method = summarize(cls.category, fields, layouts)
    doc.summary, doc.keywords = summary, kws
    doc.classification_detail = {**doc.classification_detail, "summary_method": summary_method}
    for pos, f in enumerate(fields):
        db.add(ExtractedField(document_id=doc.id, name=f.name, label=f.label, group=f.group, value=f.value, original_value=f.value,
                              items=f.items, confidence=f.confidence, source_page=f.page, supporting_text=f.supporting,
                              extraction_method=f.method, boxes=f.boxes, position=pos,
                              ocr_quality=f.ocr_quality, state=f.state if f.value else "missing", alternatives=f.alternatives))
    _done(doc, "extraction", t0)
    db.commit()

    # ---- stage 5: AI indexing (chunks + embeddings + FAISS)
    t0 = _stage(db, doc, "indexing")
    chunks = chunk_pages(layouts)
    if chunks:
        vecs = get_embedder().encode([c.embed_text for c in chunks])
        _alive(db, doc.id)
        retrieval_service.build_index(doc.id, vecs)
        for i, c in enumerate(chunks):
            db.add(DocumentChunk(document_id=doc.id, page_number=c.page, chunk_index=i, text=c.text, line_start=c.line_start,
                                 line_end=c.line_end, embedding_ref=i, boxes=c.boxes))
    _done(doc, "indexing", t0)
    doc.status, doc.processing_stage = "completed", "done"
    doc.processed_at = utcnow()
    doc.processing_ms = int((time.perf_counter() - started) * 1000)
    db.commit()
