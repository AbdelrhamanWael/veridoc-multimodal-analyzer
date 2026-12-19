"""Grounded document summary: composed from extracted fields when the document is structured, otherwise
extractive (the most central original sentences). Never generates text that is not in the document."""
from __future__ import annotations

import numpy as np

from app.services.embedding_service import get_embedder
from app.services.extraction_service import FieldResult
from app.services.layout import PageLayout
from app.utils.text import sentences

LABEL = {"invoice": "Invoice", "academic_transcript": "Academic transcript", "university_document": "University document",
         "certificate": "Certificate", "form": "Form", "business_document": "Business document", "other": "Document"}


def _v(fields: dict[str, FieldResult], k: str) -> str | None:
    f = fields.get(k)
    return f.value if f and f.value else None


def summarize(category: str, fields: list[FieldResult], layouts: list[PageLayout]) -> tuple[str, str]:
    """Returns (summary, method) where method is 'from-extracted-fields' or 'extractive'."""
    f = {x.name: x for x in fields}
    parts: list[str] = []
    if category == "invoice" and _v(f, "total_amount"):
        s = f"Invoice {_v(f, 'invoice_number') or ''}".replace("  ", " ").strip()
        if _v(f, "seller_name"):
            s += f" issued by {_v(f, 'seller_name')}"
        if _v(f, "buyer_name"):
            s += f" to {_v(f, 'buyer_name')}"
        if _v(f, "invoice_date"):
            s += f", dated {_v(f, 'invoice_date')}"
        s += f". Total amount: {_v(f, 'total_amount')}"
        if _v(f, "due_date"):
            s += f", due {_v(f, 'due_date')}"
        return s + ".", "from-extracted-fields"
    if category == "academic_transcript" and (_v(f, "student_name") or _v(f, "gpa")):
        s = "Academic transcript" + (f" of {_v(f, 'student_name')}" if _v(f, "student_name") else "")
        if _v(f, "university_name"):
            s += f" from {_v(f, 'university_name')}"
        n = len(f["courses"].items or []) if "courses" in f and f["courses"].items else 0
        if n:
            s += f", listing {n} courses"
        if _v(f, "gpa"):
            s += f" with a GPA of {_v(f, 'gpa')}"
        return s + ".", "from-extracted-fields"
    if category == "university_document" and _v(f, "student_name"):
        s = f"University document concerning {_v(f, 'student_name')}"
        if _v(f, "university_name"):
            s += f" at {_v(f, 'university_name')}"
        if _v(f, "academic_term"):
            s += f" for {_v(f, 'academic_term')}"
        if _v(f, "gpa"):
            s += f"; GPA {_v(f, 'gpa')}"
        return s + ".", "from-extracted-fields"
    if category == "certificate" and _v(f, "recipient_name"):
        s = f"{_v(f, 'certificate_title') or 'Certificate'} awarded to {_v(f, 'recipient_name')}"
        if _v(f, "issuing_organization"):
            s += f" by {_v(f, 'issuing_organization')}"
        if _v(f, "issue_date"):
            s += f" on {_v(f, 'issue_date')}"
        return s + ".", "from-extracted-fields"
    if category == "form" and _v(f, "form_title"):
        typed = [x.label for x in fields if x.name in ("full_name", "date_of_birth", "national_id", "email", "phone") and x.value]
        extra = (typed + [x.label for x in fields if x.group == "form_field"])[:6]
        s = f"{_v(f, 'form_title')}"
        if _v(f, "full_name"):
            s += f" completed by {_v(f, 'full_name')}"
            extra = [e for e in extra if e != "Full name"]
        if extra:
            s += f". Fields: {', '.join(extra)}"
        return s + ".", "from-extracted-fields"
    # extractive fallback
    text = "\n".join(l.text for lay in layouts for l in lay.lines)
    sents = sentences(text)
    if not sents:
        return "No readable text was found in this document.", "extractive"
    if len(sents) <= 2:
        return " ".join(sents), "extractive"
    try:
        vecs = get_embedder().encode(sents[:60])
        centroid = vecs.mean(axis=0)
        sc = vecs @ centroid
        order = sorted(np.argsort(-sc)[:2])
        return " ".join(sents[i] for i in order), "extractive"
    except Exception:
        return " ".join(sents[:2]), "extractive"
