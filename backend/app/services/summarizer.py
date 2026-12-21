"""Grounded document summary: composed from extracted fields when the document is structured, otherwise
extractive (the most central original sentences). Never generates text that is not in the document."""
from __future__ import annotations

import re

import numpy as np

from app.services.embedding_service import get_embedder
from app.services.extraction_service import FieldResult
from app.services.layout import PageLayout
from app.utils.text import sentences

LABEL = {"invoice": "Invoice", "academic_transcript": "Academic transcript", "university_document": "University document",
         "certificate": "Certificate", "form": "Form", "business_document": "Business document", "other": "Document"}


def _v(fields: dict, k: str) -> str | None:
    f = fields.get(k)
    if f is None:
        return None
    v = f if isinstance(f, str) else getattr(f, "value", None)
    return v or None


Claim = tuple[str, str, list[str]]  # (separator before the claim, text of the claim, names of the fields it states)


def compose_claims(category: str, f: dict, n_courses: int = 0, form_labels: list[str] | None = None) -> list[Claim] | None:
    """Build the structured summary as claim -> source-field pairs from CURRENT field values (`f`: name -> value or object with
    .value). Returns None when the document is not structured enough (the caller then uses the extractive summary).
    Every claim lists the fields it states, so a summary can cite each claim to its own evidence."""
    c: list[Claim] = []
    v = lambda k: _v(f, k)  # noqa: E731
    if category == "invoice" and v("total_amount"):
        c.append(("", f"Invoice {v('invoice_number')}" if v("invoice_number") else "Invoice", ["invoice_number"] if v("invoice_number") else []))
        if v("seller_name"):
            c.append((" ", f"issued by {v('seller_name')}", ["seller_name"]))
        if v("buyer_name"):
            c.append((" ", f"to {v('buyer_name')}", ["buyer_name"]))
        if v("invoice_date"):
            c.append((", ", f"dated {v('invoice_date')}", ["invoice_date"]))
        c.append((". ", f"Total amount: {v('total_amount')}", ["total_amount"]))
        if v("due_date"):
            c.append((", ", f"due {v('due_date')}", ["due_date"]))
        return c
    if category == "academic_transcript" and (v("student_name") or v("gpa")):
        c.append(("", "Academic transcript", []))
        if v("student_name"):
            c.append((" ", f"of {v('student_name')}", ["student_name"]))
        if v("university_name"):
            c.append((" ", f"from {v('university_name')}", ["university_name"]))
        if n_courses:
            c.append((", ", f"listing {n_courses} courses", ["courses"]))
        if v("gpa"):
            c.append((" ", f"with a GPA of {v('gpa')}", ["gpa"]))
        return c
    if category == "university_document" and v("student_name"):
        c.append(("", f"University document concerning {v('student_name')}", ["student_name"]))
        if v("university_name"):
            c.append((" ", f"at {v('university_name')}", ["university_name"]))
        if v("academic_term"):
            c.append((" ", f"for {v('academic_term')}", ["academic_term"]))
        if v("gpa"):
            c.append(("; ", f"GPA {v('gpa')}", ["gpa"]))
        return c
    if category == "certificate" and v("recipient_name"):
        title = v("certificate_title")
        c.append(("", f"{title or 'Certificate'} awarded to {v('recipient_name')}",
                  (["certificate_title"] if title else []) + ["recipient_name"]))
        if v("issuing_organization"):
            c.append((" ", f"by {v('issuing_organization')}", ["issuing_organization"]))
        if v("issue_date"):
            c.append((" ", f"on {v('issue_date')}", ["issue_date"]))
        return c
    if category == "form" and v("form_title"):
        c.append(("", f"{v('form_title')}", ["form_title"]))
        extra = list(form_labels or [])
        if v("full_name"):
            c.append((" ", f"completed by {v('full_name')}", ["full_name"]))
            extra = [e for e in extra if e != "Full name"]
        if extra:
            c.append((". ", f"Fields: {', '.join(extra)}", []))
        return c
    return None


def join_claims(claims: list[Claim]) -> str:
    return "".join(sep + text for sep, text, _ in claims) + "."


def form_labels_of(fields: list) -> list[str]:
    typed = [x.label for x in fields if x.name in ("full_name", "date_of_birth", "national_id", "email", "phone") and x.value]
    return (typed + [x.label for x in fields if x.group == "form_field"])[:6]


_COMMON_SHORT_WORDS = frozenset({
    "a", "i", "in", "on", "at", "to", "of", "by", "is", "it", "or", "an",
    "as", "be", "we", "he", "no", "so", "up", "my", "do", "go", "if", "me", "us",
})
_LOW_OCR_NOTE = (
    "Note: OCR confidence is low on this image, so extracted text may contain recognition errors. "
    "Please upload a clearer scan or native PDF for best results."
)


def _is_noisy_sentence(s: str) -> bool:
    """Detect garbled OCR or chart/table axis noise that should not be presented as a clean summary sentence."""
    s = s.strip()
    if not s:
        return True
    non_space = [c for c in s if not c.isspace()]
    if not non_space:
        return True
    sym_ratio = sum(1 for c in non_space if not c.isalnum() and c not in ".,;:'\"()-/%$") / len(non_space)
    if "|" in s or sym_ratio > 0.16:
        return True

    tokens = re.findall(r"[A-Za-z0-9]+(?:[.'-][A-Za-z0-9]+)*", s)
    if len(tokens) < 4:
        return True

    real_words = [t for t in tokens if re.search(r"[A-Za-z]{3,}", t)]
    if len(real_words) < 2:
        return True

    fragments = sum(
        1 for t in tokens
        if (t.isalpha() and len(t) <= 2 and t.lower() not in _COMMON_SHORT_WORDS)
        or re.fullmatch(r"\d+(?:\.\d+)?", t)
    )
    if fragments / len(tokens) > 0.28:
        return True

    low_tokens = [t.lower() for t in tokens]
    if len(tokens) >= 6 and (len(set(low_tokens)) / len(tokens)) < 0.55:
        return True

    return False


def summarize(category: str, fields: list[FieldResult], layouts: list[PageLayout]) -> tuple[str, str]:
    """Returns (summary, method) where method is 'from-extracted-fields' or 'extractive'."""
    f = {x.name: x for x in fields}
    n = len(f["courses"].items or []) if "courses" in f and f["courses"].items else 0
    claims = compose_claims(category, f, n, form_labels_of(fields))
    if claims:
        return join_claims(claims), "from-extracted-fields"
    ocr_confs = [lay.mean_confidence for lay in layouts if lay.source == "ocr" and lay.mean_confidence is not None]
    mean_ocr = sum(ocr_confs) / len(ocr_confs) if ocr_confs else None
    return extractive_summary("\n".join(l.text for lay in layouts for l in lay.lines), ocr_confidence=mean_ocr)


def extractive_summary(text: str, *, ocr_confidence: float | None = None) -> tuple[str, str]:
    sents = sentences(text)
    if not sents:
        return "No readable text was found in this document.", "extractive"
    low_ocr = ocr_confidence is not None and ocr_confidence < 70.0
    clean = [s for s in sents if not _is_noisy_sentence(s)]
    if not clean:
        return _LOW_OCR_NOTE, "extractive"

    if len(clean) <= 2:
        summary_text = " ".join(clean)
    else:
        try:
            vecs = get_embedder().encode(clean[:60])
            centroid = vecs.mean(axis=0)
            sc = vecs @ centroid
            order = sorted(np.argsort(-sc)[:2])
            summary_text = " ".join(clean[i] for i in order)
        except Exception:
            summary_text = " ".join(clean[:2])

    if low_ocr:
        return f"{_LOW_OCR_NOTE} {summary_text}", "extractive"
    return summary_text, "extractive"


def current_claims(doc) -> list[Claim] | None:  # noqa: ANN001
    """Claims for a stored document built from the CURRENT field values (user corrections included)."""
    vals = {f.name: f.value for f in doc.fields}
    courses = next((f for f in doc.fields if f.name == "courses"), None)
    n = len(courses.items or []) if courses is not None and courses.value else 0
    return compose_claims(doc.document_type or "other", vals, n, form_labels_of(list(doc.fields)))


def rebuild_summary(doc) -> str:  # noqa: ANN001
    """Regenerate the stored summary after a field was corrected or reverted. A structured summary is rebuilt from the current
    values; if the document no longer has enough fields for one, the extractive summary of its stored page text is used."""
    claims = current_claims(doc)
    if claims:
        text, method = join_claims(claims), "from-extracted-fields"
    else:
        text, method = extractive_summary("\n".join(p.text for p in doc.pages), ocr_confidence=doc.ocr_confidence)
    doc.summary = text
    doc.classification_detail = {**(doc.classification_detail or {}), "summary_method": method}
    return text
