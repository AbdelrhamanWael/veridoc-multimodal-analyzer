from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import get_doc
from app.core.exceptions import NotFoundError, ValidationFailed
from app.database.database import get_db
from app.models import Document, ExtractedField, utcnow
from app.schemas.api import FieldOut, FieldUpdate
from app.services.summarizer import rebuild_summary

router = APIRouter(prefix="/documents/{doc_id}/fields", tags=["fields"])


def level(c: float | None) -> str:
    return "none" if c is None else "high" if c >= 0.80 else "medium" if c >= 0.55 else "low"


def out(f: ExtractedField) -> FieldOut:
    o = FieldOut.model_validate(f)
    o.confidence_level = level(f.confidence)  # type: ignore[assignment]
    return o


def _field(doc: Document, fid: int, db: Session) -> ExtractedField:
    f = db.get(ExtractedField, fid)
    if f is None or f.document_id != doc.id:
        raise NotFoundError("Field not found.")
    return f


@router.get("", response_model=list[FieldOut])
def list_fields(doc: Document = Depends(get_doc)) -> list[FieldOut]:
    return [out(f) for f in doc.fields]


@router.patch("/{fid}", response_model=FieldOut)
def update_field(fid: int, body: FieldUpdate, doc: Document = Depends(get_doc), db: Session = Depends(get_db)) -> FieldOut:
    f = _field(doc, fid, db)
    if f.group in ("table", "entity"):
        raise ValidationFailed("List and table fields are read-only; edit single-value fields instead.", code="field_read_only")
    value = (body.value or "").strip() or None
    f.value = value
    f.is_edited = value != f.original_value
    f.state = "corrected" if f.is_edited else (f.state if f.state != "corrected" else ("ambiguous" if f.alternatives else "extracted" if f.value else "missing"))
    f.updated_at = utcnow()
    rebuild_summary(doc)  # the summary states field values: it must follow a correction, never keep the old value
    db.commit()
    return out(f)


@router.post("/{fid}/revert", response_model=FieldOut)
def revert_field(fid: int, doc: Document = Depends(get_doc), db: Session = Depends(get_db)) -> FieldOut:
    f = _field(doc, fid, db)
    f.value, f.is_edited, f.updated_at = f.original_value, False, utcnow()
    if f.state == "corrected":
        f.state = "ambiguous" if (f.value and f.alternatives) else "extracted" if f.value else "missing"
    rebuild_summary(doc)
    db.commit()
    return out(f)
