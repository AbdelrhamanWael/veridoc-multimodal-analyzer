"""Document classification: weighted keyword/pattern evidence + zero-shot embedding similarity.

NOT a trained classifier. Two transparent signals are blended:
  1. rule evidence  - weighted regex features per category (counts are capped so one repeated word cannot dominate)
  2. embedding sim. - cosine similarity (MiniLM) between the document head and short natural-language category
                      descriptions ("prototypes"); no training involved.
The reported `confidence` is the winning category's share of the blended scores (a relative match score, not a
calibrated probability). Weak evidence in every category yields "other". Accuracy is measured on a labelled set
by evaluation/run_eval.py - see docs/evaluation.md for the measured numbers and their limits."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import numpy as np

from app.services.embedding_service import get_embedder
from app.utils.text import DATE_RE, MONEY_RE

log = logging.getLogger(__name__)

CATEGORIES = ["invoice", "form", "university_document", "academic_transcript", "certificate", "business_document", "other"]

# (regex, weight, cap)
RULES: dict[str, list[tuple[str, float, int]]] = {
    "invoice": [
        (r"\binvoice\b", 3.0, 2), (r"\b(?:inv\.?\s*(?:no|number|#))", 2.0, 1), (r"\bbill(?:ed)?\s*to\b", 2.0, 1),
        (r"\b(?:sub[\s-]?total|grand total|amount due|balance due|total due)\b", 2.0, 2), (r"\b(?:vat|tax|gst)\b", 1.0, 2),
        (r"\b(?:unit price|qty|quantity)\b", 1.5, 2), (r"\bdue date\b|\bpayment due\b", 1.5, 1), (r"\bpayment terms\b", 1.0, 1),
        (r"\bpurchase\s*order\b|\bp\.?o\.?\s*(?:no|number|#)", 3.0, 2), (r"\bvendor\b", 1.0, 1), (r"\bship(?:ping)?\s*to\b", 1.0, 1),
    ],
    "academic_transcript": [
        (r"\btranscript\b", 4.0, 1), (r"\bgpa\b|\bcgpa\b", 2.5, 2), (r"\bcredit(?:s| hours?)\b", 1.5, 2),
        (r"\bgrade\b", 1.0, 2), (r"\b(?:fall|spring|summer|autumn)\b[^\n]{0,15}\b20\d{2}\b", 1.0, 2),
        (r"\bregistrar\b", 1.0, 1), (r"\b[A-Z]{2,4}\s?\d{3}\b", 0.5, 6), (r"\bacademic record\b", 3.0, 1),
    ],
    "university_document": [
        (r"\buniversity\b|\bcollege\b|\binstitute\b", 1.5, 2), (r"\bfaculty\b", 1.5, 1), (r"\bstudent\b", 1.5, 2),
        (r"\benrol+ment\b|\benrolled\b", 2.5, 1), (r"\bregistrar\b|\bstudent affairs\b", 1.5, 1), (r"\bstudent id\b|\bid no\b", 1.5, 1),
        (r"\bto whom it may concern\b", 1.0, 1), (r"\bacademic standing\b|\bsemester\b|\bterm\b", 1.0, 2),
    ],
    "certificate": [
        (r"\bcertificate\b", 4.0, 2), (r"\bthis is to certify\b|\bcertif(?:y|ies)\b", 3.0, 1), (r"\bawarded\b|\bpresented to\b|\bconferred\b", 2.5, 1),
        (r"\bsuccessfully completed\b|\bin recognition of\b|\bachievement\b|\bcompletion\b", 2.0, 2),
        (r"\bvalid until\b|\bexpires\b|\bcredential id\b|\bcertificate no\b", 1.0, 1),
    ],
    "form": [
        (r"\bform\b", 2.5, 2), (r"\bapplication\b", 2.0, 1), (r"\bregistration\b", 1.5, 1), (r"\bapplicant\b", 1.5, 1),
        (r"\b(?:date of birth|dob)\b", 2.0, 1), (r"\b(?:signature|sign here)\b", 1.5, 1), (r"\b(?:national id|passport)\b", 1.5, 1),
        (r"\[\s?[x ]?\s?\]", 1.0, 2), (r"\bblock letters\b|\bplease (?:complete|fill)\b", 1.5, 1), (r"\b(?:full name|phone|e-?mail)\s*:?", 1.0, 3),
    ],
    "business_document": [
        (r"\bagreement\b|\bcontract\b|\bmemorandum\b|\bproposal\b|\bminutes\b", 3.0, 2), (r"\bparties\b|\bthe (?:provider|client|company)\b", 2.0, 2),
        (r"\bconfidential(?:ity)?\b|\btermination\b|\bliabilit", 1.5, 2), (r"\bscope of (?:services|work)\b|\bfees?\b|\bpayment\b", 1.0, 2),
        (r"\b(?:reference|ref)\b\s*[:#]", 1.0, 1), (r"\bquarter(?:ly)?\b|\bpolicy\b|\breport\b", 0.5, 2),
    ],
}
NORM = {"invoice": 12.0, "academic_transcript": 9.0, "university_document": 9.0, "certificate": 9.0, "form": 9.0, "business_document": 9.0}

PROTOTYPES: dict[str, list[str]] = {
    "invoice": ["An invoice listing items, quantities and prices with subtotal, tax and total amount due, issued by a seller to a buyer.",
                "A bill or receipt with invoice number, invoice date, due date and payment terms.",
                "A purchase order from a customer to a vendor listing items, quantities, unit prices, taxes and the total."],
    "form": ["An application or registration form with labelled fields to fill in such as name, date of birth, ID number, email and signature.",
             "A questionnaire or request form with blanks and checkboxes."],
    "university_document": ["A university letter or student document confirming enrollment, student ID, faculty, academic term and GPA.",
                            "A document issued by a university registrar or student affairs office about a student."],
    "academic_transcript": ["An official academic transcript listing courses, credit hours, grades per semester and cumulative GPA.",
                            "A student academic record with course codes, grades and total credits."],
    "certificate": ["A certificate of achievement or completion awarded to a recipient by an issuing organization.",
                    "This is to certify that the named person has successfully completed a course, with date of issue."],
    "business_document": ["A business agreement, contract, memo or report between companies describing parties, scope, fees and terms.",
                          "A corporate document such as meeting minutes, proposal or policy."],
    "other": ["A general article, essay or letter that is not an invoice, form, transcript, certificate or business agreement."],
}


@dataclass
class Classification:
    category: str
    confidence: float
    scores: dict[str, float]
    rule_scores: dict[str, float]
    embed_scores: dict[str, float]
    method: str
    # confident | uncertain | abstained. HEURISTIC: thresholds are hand-set, not calibrated on independent labelled data.
    status: str = "confident"
    margin: float | None = None  # blended-score gap between the best type and the runner-up


ABSTAIN_LEVEL = 0.22
UNCERTAIN_LEVEL = 0.35   # best blended score below this (but above ABSTAIN_LEVEL): the type is a weak guess
UNCERTAIN_MARGIN = 0.08  # runner-up this close to the best type: the two are hard to tell apart
_proto_cache: dict[str, np.ndarray] = {}


# Captions of the buttons in a fillable PDF ("Reset Form", "Print Form") say nothing about the kind of document.
_FORM_BUTTONS = re.compile(r"\b(?:reset|save|print|submit|clear|email|e-mail)\s+form\b", re.I)


def rule_scores(text: str) -> dict[str, float]:
    text = _FORM_BUTTONS.sub(" ", text)
    low = text.lower()
    out: dict[str, float] = {}
    for cat, feats in RULES.items():
        total = 0.0
        for rx, w, cap in feats:
            case_sensitive = rx.startswith(r"\b[A-Z]")  # course-code pattern must see original casing
            n = len(re.findall(rx, text if case_sensitive else low))
            total += w * min(n, cap)
        if cat == "invoice" and len(re.findall(MONEY_RE, text)) >= 4 and re.search(r"total", low):
            total += 1.5
        if cat == "certificate" and len(re.findall(DATE_RE, text)) >= 1 and len(text.split()) < 140:
            total += 0.5
        out[cat] = min(1.0, total / NORM[cat])
    return out


def match_shares(scores: dict[str, float]) -> dict[str, float]:
    """Each type's share of the match: softmax over the blended scores (temperature 0.1). A relative score, not a probability.
    The single source for the reported confidence and for the runner-up types shown next to it."""
    cats = [c for c in CATEGORIES if c in scores]
    vals = np.array([scores[c] for c in cats])
    e = np.exp((vals - vals.max()) / 0.1)
    return {c: round(float(x / e.sum()), 3) for c, x in zip(cats, e)}


def classify(text: str, *, use_embeddings: bool = True) -> Classification:
    head = text[:2500]
    rs = rule_scores(text)
    es: dict[str, float] = {}
    if use_embeddings and text.strip():
        try:
            emb = get_embedder()
            if not _proto_cache:
                for cat, sents in PROTOTYPES.items():
                    _proto_cache[cat] = emb.encode(sents)
            q = emb.encode([head])[0]
            for cat, mat in _proto_cache.items():
                es[cat] = float(np.max(mat @ q))
        except Exception as exc:  # model unavailable -> rules only, reported in `method`
            log.warning("Embedding classification unavailable: %s", type(exc).__name__)
            es = {}
    method = "rules+embedding-prototypes" if es else "rules-only"
    scores: dict[str, float] = {}
    for cat in CATEGORIES:
        if cat == "other":
            continue
        e = max(0.0, es.get(cat, 0.0))
        scores[cat] = (0.65 * rs[cat] + 0.35 * min(1.0, e / 0.6)) if es else rs[cat]
    best = max(scores, key=scores.get)  # type: ignore[arg-type]
    top = scores[best]
    # abstain to "other" when nothing is convincing (weak rule evidence AND embeddings no closer than the generic prototype)
    other_sim = es.get("other", 0.0)
    abstain = top < ABSTAIN_LEVEL or bool(es and es.get(best, 0) < other_sim and rs[best] < 0.35)
    ranked = sorted(scores.values(), reverse=True)
    margin = round(ranked[0] - ranked[1], 3) if len(ranked) > 1 else None
    scores["other"] = top + 0.01 if abstain else ABSTAIN_LEVEL
    status = "confident"
    if abstain:
        best, status = "other", "abstained"
    elif top < UNCERTAIN_LEVEL or (margin is not None and margin < UNCERTAIN_MARGIN):
        status = "uncertain"
    # confidence: softmax over the blended scores (temperature 0.1). A relative match score, not a calibrated probability.
    conf = match_shares(scores)[best]
    return Classification(best, conf, {k: round(v, 3) for k, v in scores.items()},
                          {k: round(v, 3) for k, v in rs.items()}, {k: round(v, 3) for k, v in es.items()}, method,
                          status, margin)
