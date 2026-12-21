from __future__ import annotations

import io
from pathlib import Path

import cv2
import numpy as np
from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_doc
from app.core.config import get_settings
from app.core.exceptions import Conflict, NotFoundError
from app.database.database import get_db
from app.models import Document, DocumentPage, ExtractedField
from app.schemas.api import (BulkDelete, DocumentDetail, DocumentList, DocumentOut, PageDetail, PageSummary, StageInfo, StatusOut)
from app.services import document_service as ds
from app.services import layoutlmv3_service, pdf_service, yolo_service
from app.services.classification_service import match_shares
from app.workers.processor import queue

router = APIRouter(prefix="/documents", tags=["documents"])

STAGE_LABELS = [("preprocessing", "Image preprocessing"), ("ocr", "OCR extraction"), ("classification", "Document classification"),
                ("extraction", "Information extraction"), ("indexing", "AI indexing")]
SORTS = {"uploaded_at": Document.uploaded_at, "name": func.lower(Document.original_filename), "type": Document.document_type,
         "size": Document.file_size}


def to_out(doc: Document, db: Session | None = None) -> DocumentOut:
    out = DocumentOut.model_validate(doc)
    out.thumbnail_url = f"/api/documents/{doc.id}/thumbnail"
    out.field_count = sum(1 for f in doc.fields if f.value and f.group != "entity")
    return out


@router.post("", response_model=DocumentOut, status_code=201)
def upload(file: UploadFile = File(...), db: Session = Depends(get_db)) -> DocumentOut:
    doc = ds.validate_and_store(db, file.filename or "document", file.content_type, file.file)
    queue.submit(doc.id)
    return to_out(doc, db)


@router.get("", response_model=DocumentList)
def list_documents(search: str | None = None, type: str | None = None, status: str | None = None,
                   sort: str = Query("uploaded_at", pattern="^(uploaded_at|name|type|size)$"),
                   order: str = Query("desc", pattern="^(asc|desc)$"), page: int = Query(1, ge=1),
                   page_size: int = Query(24, ge=1, le=100), db: Session = Depends(get_db)) -> DocumentList:
    q = select(Document)
    if search and search.strip():
        like = "%" + search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        q = q.where(or_(Document.original_filename.ilike(like, escape="\\"), Document.summary.ilike(like, escape="\\"),
                        exists().where(ExtractedField.document_id == Document.id, ExtractedField.value.ilike(like, escape="\\")),
                        exists().where(DocumentPage.document_id == Document.id, DocumentPage.text.ilike(like, escape="\\"))))
    if type:
        q = q.where(Document.document_type == type) if type != "unclassified" else q.where(Document.document_type.is_(None))
    if status:
        q = q.where(Document.status == status)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    col = SORTS[sort]
    q = q.order_by(col.desc() if order == "desc" else col.asc(), Document.uploaded_at.desc()).offset((page - 1) * page_size).limit(page_size)
    docs = db.scalars(q).all()
    return DocumentList(items=[to_out(d, db) for d in docs], total=total, page=page, page_size=page_size)


@router.get("/{doc_id}", response_model=DocumentDetail)
def get_document(doc: Document = Depends(get_doc)) -> DocumentDetail:
    d = DocumentDetail.model_validate(doc)
    base = to_out(doc)
    d.thumbnail_url, d.field_count = base.thumbnail_url, base.field_count
    pdir = ds.processed_dir(doc.id)
    d.pages = [PageSummary.model_validate(p).model_copy(update={"has_processed_image": (pdir / f"page_{p.page_number}.png").exists()})
               for p in doc.pages]
    cd = d.classification_detail
    if cd and cd.get("scores"):  # the runner-up types, so the UI can show a close call instead of a single confident-looking label
        d.classification_detail = {**cd, "shares": match_shares(cd["scores"])}
    return d


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc: Document = Depends(get_doc), db: Session = Depends(get_db)) -> Response:
    ds.delete_document(db, doc)
    return Response(status_code=204)


@router.post("/bulk-delete")
def bulk_delete(body: BulkDelete, db: Session = Depends(get_db)) -> dict:
    n = 0
    for i in set(body.ids):
        doc = db.get(Document, i) if len(i) == 32 else None
        if doc:
            ds.delete_document(db, doc)
            n += 1
    return {"deleted": n}


@router.get("/{doc_id}/status", response_model=StatusOut)
def get_status(doc: Document = Depends(get_doc)) -> StatusOut:
    timings = doc.stage_timings or {}
    keys = [k for k, _ in STAGE_LABELS]
    cur = keys.index(doc.processing_stage) if doc.processing_stage in keys else (len(keys) if doc.processing_stage == "done" else -1)
    sources = [p.source for p in doc.pages]
    stages: list[StageInfo] = []
    for i, (k, label) in enumerate(STAGE_LABELS):
        if doc.status == "completed" or (k in timings and doc.status != "failed" and i < cur):
            state = "done"
        elif doc.status == "failed" and i == cur:
            state = "failed"
        elif doc.status == "failed" and i < cur:
            state = "done"
        elif doc.status == "processing" and i == cur:
            state = "active"
        else:
            state = "pending"
        note = None
        if state == "done" and sources:
            n_ocr = sources.count("ocr")
            if k in ("preprocessing", "ocr") and n_ocr == 0:
                state, note = "skipped", "Native text layer found - no OCR needed"
            elif k == "ocr" and n_ocr < len(sources):
                note = f"OCR on {n_ocr} of {len(sources)} pages; the rest used native text"
        stages.append(StageInfo(key=k, label=label, state=state, duration_ms=timings.get(k), note=note))
    done_n = sum(1 for s in stages if s.state in ("done", "skipped"))
    return StatusOut(id=doc.id, status=doc.status, stage=doc.processing_stage, queued=doc.status == "uploaded",
                     progress=round(done_n / len(stages), 2), stages=stages, error_message=doc.error_message, attempts=doc.attempts)


@router.post("/{doc_id}/reprocess", response_model=DocumentOut)
def reprocess(doc: Document = Depends(get_doc), db: Session = Depends(get_db)) -> DocumentOut:
    if doc.status in ("uploaded", "processing") or queue.is_active(doc.id):
        raise Conflict("This document is already queued or being processed.")
    doc.status, doc.processing_stage, doc.error_message = "uploaded", "queued", None
    db.commit()
    queue.submit(doc.id)
    return to_out(doc, db)


# ----------------------------------------------------------------------------- files and images
@router.get("/{doc_id}/file")
def original_file(doc: Document = Depends(get_doc)) -> FileResponse:
    return FileResponse(ds.file_path(doc), media_type=doc.mime_type, content_disposition_type="inline",
                        filename=doc.original_filename, headers={"X-Content-Type-Options": "nosniff"})


def _render(doc: Document, page: int, width: int) -> Path:
    cache = ds.processed_dir(doc.id)
    cache.mkdir(parents=True, exist_ok=True)
    out = cache / f"r{page}_{width}.jpg"
    if out.exists():
        return out
    path = ds.file_path(doc)
    if doc.mime_type == "application/pdf":
        pdf = pdf_service.open_pdf(path)
        try:
            if not 1 <= page <= pdf.page_count:
                raise NotFoundError("Page not found.")
            img = pdf_service.render_page(pdf[page - 1], width=width)
        finally:
            pdf.close()
    else:
        if page != 1:
            raise NotFoundError("Page not found.")
        img = ds.load_image_bgr(path)
        h, w = img.shape[:2]
        if w > width:
            img = cv2.resize(img, (width, int(h * width / w)), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(out), img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return out


@router.get("/{doc_id}/thumbnail")
def thumbnail(doc: Document = Depends(get_doc)) -> FileResponse:
    return FileResponse(_render(doc, 1, 360), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})


@router.get("/{doc_id}/pages", response_model=list[PageSummary])
def list_pages(doc: Document = Depends(get_doc)) -> list[PageSummary]:
    pdir = ds.processed_dir(doc.id)
    return [PageSummary.model_validate(p).model_copy(update={"has_processed_image": (pdir / f"page_{p.page_number}.png").exists()}) for p in doc.pages]


def _page(doc: Document, n: int, db: Session) -> DocumentPage:
    p = db.query(DocumentPage).filter_by(document_id=doc.id, page_number=n).first()
    if p is None:
        raise NotFoundError("Page not found.")
    return p


@router.get("/{doc_id}/pages/{n}", response_model=PageDetail)
def page_detail(n: int, words: bool = False, doc: Document = Depends(get_doc), db: Session = Depends(get_db)) -> PageDetail:
    p = _page(doc, n, db)
    layout = p.layout or {"lines": []}
    lines = [{"index": l["i"], "text": l["t"], "box": l["b"], "conf": l["c"],
              "words": [{"text": w[0], "box": w[1:5], "conf": w[5]} for w in l["w"]] if words else None} for l in layout["lines"]]
    base = PageSummary.model_validate(p).model_copy(update={"has_processed_image": (ds.processed_dir(doc.id) / f"page_{n}.png").exists()})
    return PageDetail(**base.model_dump(), text=p.text, lines=lines)


@router.get("/{doc_id}/pages/{n}/image")
def page_image(n: int, variant: str = Query("original", pattern="^(original|processed)$"), w: int = Query(1100, ge=120, le=2400),
               doc: Document = Depends(get_doc)) -> FileResponse:
    if variant == "processed":
        f = ds.processed_dir(doc.id) / f"page_{n}.png"
        if not f.exists():
            raise NotFoundError("No processed image for this page (native text pages are not preprocessed).")
        return FileResponse(f, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})
    return FileResponse(_render(doc, n, w), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})


@router.get("/{doc_id}/text")
def full_text(doc: Document = Depends(get_doc)) -> dict:
    pages = [{"page": p.page_number, "text": p.text, "source": p.source} for p in doc.pages]
    return {"pages": pages, "full_text": "\n\n".join(p["text"] for p in pages)}


@router.post("/{doc_id}/extract-layoutlmv3")
def extract_layoutlmv3(doc: Document = Depends(get_doc)) -> dict:
    if doc.status != "completed":
        raise Conflict("Document processing has not completed yet.")
    return layoutlmv3_service.extract_document(doc)


@router.post("/{doc_id}/detect-elements")
def detect_elements(
    conf: float = Query(0.25, ge=0.05, le=0.95),
    iou: float = Query(0.45, ge=0.1, le=0.95),
    doc: Document = Depends(get_doc),
) -> dict:
    if doc.status != "completed":
        raise Conflict("Document processing has not completed yet.")
    return yolo_service.detect_document(doc, conf=conf, iou_thresh=iou)


@router.post("/{doc_id}/extract-combined")
def extract_combined(
    conf: float = Query(0.25, ge=0.05, le=0.95),
    iou: float = Query(0.45, ge=0.1, le=0.95),
    doc: Document = Depends(get_doc),
) -> dict:
    if doc.status != "completed":
        raise Conflict("Document processing has not completed yet.")
    return yolo_service.combine_document(doc, conf=conf, iou_thresh=iou)
