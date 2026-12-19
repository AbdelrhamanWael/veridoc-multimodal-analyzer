"""Question answering over processed documents.

Routing (every path returns evidence with page references; nothing is generated that is not in the document):
  1. field intent   - the question asks for a known extracted field (uses the current, possibly user-corrected value)
  2. list intent    - dates, courses, amounts, organisations, form fields, sections
  3. summary intent - the stored grounded summary
  4. retrieval + extractive transformer QA (DistilBERT-SQuAD) with abstention gating
The SQuAD model cannot say "no answer", so abstention uses (a) question->passage cosine similarity, (b) the span's own
probability and (c) a question-type check. The reported `score` is the model's span probability, never an invented
confidence."""
from __future__ import annotations

import logging
import re
import time
from dataclasses import asdict, dataclass, field

import numpy as np
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import ChatMessage, Document, DocumentChunk, DocumentPage, ExtractedField
from app.services import retrieval_service as rs
from app.services.embedding_service import get_embedder
from app.services.layout import PageLayout, boxes_to_json, locate_in, union
from app.services.qa_model import get_qa
from app.utils.text import DATE_RE

log = logging.getLogger(__name__)

# a passage this similar to the question is trusted even when no key term is shared (paraphrased questions)
SUPPORT_BYPASS_SIMILARITY = 0.45


@dataclass
class Evidence:
    document_id: str
    filename: str
    page: int
    text: str
    kind: str                    # field | chunk | summary
    score: float | None = None   # retrieval cosine similarity (chunk) - None for field evidence
    boxes: list[dict] = field(default_factory=list)
    span: list[int] | None = None  # [start, end] of the answer inside `text`
    field_name: str | None = None
    primary: bool = False


@dataclass
class Answer:
    answer: str | None
    answerable: bool
    method: str                  # extracted-field | list | summary | transformer-qa | none
    kind: str                    # fact | list | summary | span
    score: float | None          # QA span probability (transformer-qa only)
    retrieval_score: float | None
    evidence: list[Evidence]
    reason: str | None = None
    elapsed_ms: int = 0

    def to_json(self) -> dict:
        d = asdict(self)
        return d


# ----------------------------------------------------------------------------- intents
# (candidate fields in priority order, trigger regexes, paraphrases for the embedding fallback)
INTENTS: list[tuple[list[str], list[str], list[str]]] = [
    (["credit_hours"], [r"credit\s*hours?", r"total credits?"], ["How many credit hours are there?"]),
    (["gpa"], [r"\bc?gpa\b", r"grade point"], ["What is the student's GPA?", "What is the cumulative grade point average?"]),
    (["subtotal"], [r"sub[\s-]?total", r"before tax", r"net amount"], ["What is the subtotal?"]),
    (["tax_amount"], [r"\b(?:tax|vat|gst)\b"], ["How much tax is charged?"]),
    (["total_amount"], [r"\btotal\b", r"amount due", r"balance due", r"how much (?:is|do|does|must|should|to)", r"grand total", r"amount to pay"],
     ["What is the total amount?", "How much is the total?", "What is the amount due?"]),
    (["invoice_number"], [r"invoice\s*(?:number|no\b|#|id)", r"\binv\.?\s*(?:no|number)"], ["What is the invoice number?"]),
    (["due_date"], [r"due\s*date", r"payment due", r"when (?:is|was|must).*\bdue\b", r"\bdue (?:on|by)\b"], ["What is the due date?", "When is the payment due?"]),
    (["currency"], [r"\bcurrency\b"], ["Which currency is used?"]),
    (["student_id"], [r"student\s*(?:id|number|no\b)", r"\bid\s*(?:number|no)\b.*student"], ["What is the student ID?"]),
    (["academic_term"], [r"\b(?:term|semester|academic year)\b"], ["What academic term does this document belong to?"]),
    (["faculty"], [r"\bfaculty\b", r"\bcollege\b.*\bstudent\b", r"which (?:school|department)"], ["Which faculty is the student in?"]),
    (["student_name", "full_name", "recipient_name"],
     [r"student'?s? name", r"name of the (?:student|applicant|recipient)", r"who is the (?:student|applicant|recipient)",
      r"(?:applicant|recipient)'?s? (?:full )?name", r"\bfull name\b", r"who (?:received|was awarded|is this (?:certificate|transcript) for)"],
     ["What is the student's name?", "Who is the recipient of this certificate?", "What is the applicant's full name?"]),
    (["date_of_birth"], [r"date of birth", r"\bdob\b", r"when (?:was|is).*born", r"birth ?date"], ["What is the date of birth?"]),
    (["national_id"], [r"national id", r"passport", r"identification (?:number|no)", r"\bid number\b"], ["What is the ID number?"]),
    (["email"], [r"e-?mail"], ["What is the email address?"]),
    (["phone"], [r"phone|mobile|telephone|contact number"], ["What is the phone number?"]),
    (["certificate_title"], [r"certificate title", r"type of certificate", r"what (?:kind|type) of certificate"], ["What is the title of the certificate?"]),
    (["expiration_date"], [r"expir", r"valid (?:until|till|through)", r"\bvalidity\b"], ["When does it expire?"]),
    (["buyer_name"], [r"billed to", r"bill to", r"\b(?:buyer|customer|client)\b", r"invoiced to", r"who (?:is|was) (?:the )?invoice"],
     ["Who is the buyer?", "Who is the invoice billed to?"]),
    (["issuing_organization", "seller_name", "university_name"],
     [r"who (?:issued|sent|created|provided|published|authori[sz]ed)", r"issued by", r"issuer", r"issuing (?:organi[sz]ation|body)",
      r"\b(?:seller|vendor|supplier)\b", r"which (?:organi[sz]ation|company|university|institution)"],
     ["Who issued this document?", "Which organization issued this?", "Who is the seller?"]),
    (["university_name"], [r"\buniversity\b"], ["Which university is this?"]),
    (["issue_date", "invoice_date", "effective_date"],
     [r"when (?:was|is) (?:this|the|it)?.*\b(?:issued|dated|created|awarded|written)\b", r"date of issue", r"issue date", r"invoice date", r"issued on",
      r"effective date", r"what (?:is|was) the date"], ["When was this document issued?", "What is the date of the document?"]),
    (["reference_number"], [r"reference (?:number|no)", r"\bref\b"], ["What is the reference number?"]),
    (["form_title", "document_title"], [r"title of (?:this|the) (?:form|document)", r"what (?:form|document) is this"], ["What is the title of this form?"]),
]
LIST_INTENTS: list[tuple[str, list[str]]] = [
    ("courses", [r"\bcourses?\b", r"\bsubjects?\b", r"\bmodules?\b", r"\bgrades?\b"]),
    ("dates", [r"\bdates?\b"]),
    ("amounts", [r"\b(?:amounts|prices|costs|payments)\b"]),
    ("organizations", [r"\b(?:organi[sz]ations|companies|institutions)\b"]),
    ("sections", [r"\b(?:sections|headings|chapters|clauses|structure|contents)\b"]),
    ("form_fields", [r"requirements?", r"required (?:fields|information)", r"what (?:information|fields|details)", r"fields? (?:in|of|on)", r"what .* (?:fill|provide|submit)"]),
]
LIST_TRIGGER = re.compile(r"\b(?:list|which|what are|show|give me|all|name the|enumerate)\b|\bimportant\b|requirements?", re.I)
SUMMARY_RX = re.compile(r"what\s+(?:is|'s)\s+(?:this|the)\s+(?:document|file|doc|letter|form|certificate|invoice|transcript)?\s*about|summari[sz]e|summary|overview|describe this|main (?:topic|point|idea)", re.I)

_intent_cache: dict | None = None


def _intent_matrix():  # noqa: ANN202
    global _intent_cache
    if _intent_cache is None:
        emb = get_embedder()
        qs, owner = [], []
        for i, (_, _, paras) in enumerate(INTENTS):
            for p in paras:
                qs.append(p)
                owner.append(i)
        _intent_cache = {"vecs": emb.encode(qs), "owner": owner}
    return _intent_cache


def match_intent(question: str, available: dict[str, ExtractedField], *, use_embeddings: bool = True) -> tuple[int, list[str], str] | None:
    """Return (intent index, candidate field names present in the document, how it matched) or None."""
    q = question.lower()
    for i, (fields, rxs, _) in enumerate(INTENTS):
        if any(re.search(rx, q) for rx in rxs):
            present = [f for f in fields if f in available and available[f].value]
            if present:
                return i, present, "pattern"
    if use_embeddings:
        try:
            m = _intent_matrix()
            qv = get_embedder().encode([question])[0]
            sims = m["vecs"] @ qv
            j = int(np.argmax(sims))
            if sims[j] >= 0.72:
                i = m["owner"][j]
                present = [f for f in INTENTS[i][0] if f in available and available[f].value]
                if present:
                    return i, present, "embedding"
        except Exception:
            pass
    return None


# ----------------------------------------------------------------------------- helpers
_CURRENCY = re.compile(r"[$\u20ac\u00a3]|\b(?:USD|EUR|GBP|EGP|SAR|AED|CAD|AUD)\b|\b(?:dollars?|euros?|pounds?)\b", re.I)
_MONEY_Q = re.compile(r"\b(?:amount|price|cost|fee|fees|total|paid|payment|payable|balance|charge[sd]?|how much)\b", re.I)
_GENERIC = {"what", "which", "who", "whom", "whose", "when", "where", "why", "how", "many", "much", "does", "mentioned", "stated", "listed",
            "document", "report", "text", "page", "name", "number", "date", "period", "tell", "give", "show", "find"}


def _stem(w: str) -> str:
    return w[:5]


def question_support(question: str, passage: str) -> float:
    """Share of the question's content words (5-letter prefixes) that occur in the passage. 1.0 when the question has none."""
    from app.utils.text import STOPWORDS
    terms = {_stem(w) for w in re.findall(r"[a-z0-9]+", question.lower()) if len(w) > 2 and w not in STOPWORDS and w not in _GENERIC}
    if not terms:
        return 1.0
    have = {_stem(w) for w in re.findall(r"[a-z0-9]+", passage.lower())}
    return len(terms & have) / len(terms)


def _type_ok(question: str, span: str, passage: str = "") -> bool:
    q = question.lower()
    if _MONEY_Q.search(q) and not (_CURRENCY.search(span) or _CURRENCY.search(passage)):
        return False
    if re.search(r"^\s*when\b|\bwhat (?:date|year|day)\b|\bwhich (?:date|year)\b", q):
        return bool(re.search(DATE_RE, span) or re.search(r"\b(?:19|20)\d{2}\b", span))
    if re.search(r"\bhow (?:much|many)\b|\bamount\b|\bprice\b|\bcost\b|\bfee\b|\bnumber of\b", q):
        return bool(re.search(r"\d", span))
    if re.search(r"^\s*who\b|\bwhose\b|\bwhich (?:company|organi[sz]ation|university|person)\b", q):
        return bool(re.search(r"[A-Z][a-z]+|[A-Z]{3,}", span)) and not re.fullmatch(r"[\d\W]+", span)
    return True


def _is_followup(q: str) -> bool:
    """A follow-up is a fragment that cannot stand alone: very short, an explicit continuation ("and ...", "what about ..."),
    or one that refers back with a pronoun. A short but complete question ("Which airline operated the flight?") is NOT a
    follow-up: prepending the previous question to it pulls an unrelated passage into retrieval and defeats abstention."""
    words = q.split()
    return len(words) <= 3 or bool(re.match(r"^\s*(?:and|what about|how about|also|then)\b", q, re.I)) or \
        bool(re.search(r"\b(?:it|its|that|this one|those|them|he|she|they)\b", q, re.I) and len(words) <= 9)


def _page_layout(db: Session, doc_id: str, page: int) -> PageLayout | None:
    p = db.query(DocumentPage).filter_by(document_id=doc_id, page_number=page).first()
    if p is None or not p.layout:
        return None
    return PageLayout.from_json(p.layout)


def _field_evidence(doc: Document, f: ExtractedField) -> Evidence:
    return Evidence(doc.id, doc.original_filename, f.source_page or 1, f.supporting_text or (f.value or ""), "field",
                    None, f.boxes or [], field_name=f.name, primary=True)


# ----------------------------------------------------------------------------- engine
def answer_question(db: Session, doc_ids: list[str], question: str, history: list[tuple[str, str]] | None = None,
                    *, use_embeddings: bool = True, thresholds: dict | None = None, use_intents: bool = True) -> Answer:
    t0 = time.time()
    s = get_settings()
    th = {"retrieval": s.retrieval_min_similarity, "qa": s.qa_min_score, **(thresholds or {})}
    question = question.strip()
    docs = [d for d in (db.get(Document, i) for i in doc_ids) if d is not None and d.status == "completed"]
    if not docs:
        return Answer(None, False, "none", "fact", None, None, [], "No processed document is available to answer from.")
    prev_q = next((t for r, t in reversed(history or []) if r == "user"), None)
    retrieval_q = f"{prev_q} {question}" if prev_q and _is_followup(question) else question

    fields_by_doc = {d.id: {f.name: f for f in d.fields} for d in docs}

    # 1. summary
    if use_intents and SUMMARY_RX.search(question):
        lines, ev = [], []
        for d in docs:
            if d.summary:
                lines.append(d.summary if len(docs) == 1 else f"{d.original_filename}: {d.summary}")
                first = db.query(DocumentChunk).filter_by(document_id=d.id).order_by(DocumentChunk.chunk_index).first()
                if first:
                    ev.append(Evidence(d.id, d.original_filename, first.page_number, first.text, "summary", None, first.boxes or [], primary=True))
        if lines:
            return Answer("\n".join(lines), True, "summary", "summary", None, None, ev,
                          reason="Grounded summary built from the document's own text and extracted fields.",
                          elapsed_ms=int((time.time() - t0) * 1000))

    # 2. list intents
    if use_intents and LIST_TRIGGER.search(question):
        for name, rxs in LIST_INTENTS:
            if any(re.search(rx, question, re.I) for rx in rxs):
                out_lines, ev = [], []
                for d in docs:
                    out_lines += _list_answer(db, d, name, fields_by_doc[d.id], len(docs) > 1, ev)
                if out_lines:
                    return Answer("\n".join(out_lines), True, "list", "list", None, None, ev,
                                  elapsed_ms=int((time.time() - t0) * 1000))

    # 3. field intent (single answer per document)
    for d in (docs if use_intents else []):
        m = match_intent(question, fields_by_doc[d.id], use_embeddings=use_embeddings)
        if m:
            _, present, how = m
            f = fields_by_doc[d.id][present[0]]
            ev = [_field_evidence(d, f)]
            val = f.value
            if len(docs) > 1:
                val = f"{d.original_filename}: {val}"
            return Answer(val, True, "extracted-field", "fact", None, None, ev,
                          reason=f"Answered from the extracted field '{f.label}'"
                                 + (" (value corrected by the user)." if f.is_edited else f" ({f.extraction_method})."),
                          elapsed_ms=int((time.time() - t0) * 1000))

    # 4. retrieval + extractive QA
    chunk_rows: dict[tuple[str, int], DocumentChunk] = {}
    for d in docs:
        for c in d.chunks:
            if c.embedding_ref is not None:
                chunk_rows[(d.id, c.embedding_ref)] = c
    texts = {k: c.text for k, c in chunk_rows.items()}
    qv = get_embedder().encode([retrieval_q])[0]
    hits = rs.search([d.id for d in docs], qv, s.retrieval_top_k, question=retrieval_q, texts=texts)
    if not hits:
        return Answer(None, False, "none", "span", None, None, [], "The document has no searchable text.",
                      int((time.time() - t0) * 1000))
    top = hits[0]
    related = [_chunk_evidence(db, docs, chunk_rows[(h.document_id, h.row)], h.dense) for h in hits[:3] if (h.document_id, h.row) in chunk_rows]
    if top.dense < th["retrieval"]:
        return Answer(None, False, "transformer-qa", "span", None, round(top.dense, 3), related,
                      "No passage in the document is semantically related to the question.", int((time.time() - t0) * 1000))
    qa = get_qa()
    best = None
    for h in hits[: s.qa_contexts]:
        c = chunk_rows.get((h.document_id, h.row))
        if c is None:
            continue
        span = qa.answer(question, c.text)
        if span is None or not _type_ok(question, span.text, c.text):
            continue
        if best is None or span.score > best[0].score:
            best = (span, c, h)
    if best is None or best[0].score < th["qa"]:
        return Answer(None, False, "transformer-qa", "span", round(best[0].score, 3) if best else None, round(top.dense, 3),
                      related, "The model found no sufficiently supported answer in the document.", int((time.time() - t0) * 1000))
    span, chunk, hit = best
    if question_support(question, chunk.text) == 0.0 and hit.dense < SUPPORT_BYPASS_SIMILARITY:
        return Answer(None, False, "transformer-qa", "span", round(span.score, 3), round(hit.dense, 3), related,
                      "None of the question's key terms appear in the best-matching passage, so no answer is given.",
                      int((time.time() - t0) * 1000))
    ev = _chunk_evidence(db, docs, chunk, hit.dense, span=span.text, primary=True)
    others = [e for e in related if not (e.page == ev.page and e.text == ev.text)]
    return Answer(span.text.strip(" ,;"), True, "transformer-qa", "span", round(span.score, 3), round(hit.dense, 3),
                  [ev] + others[:2], reason="Extractive answer span selected by the QA transformer from the retrieved passage.",
                  elapsed_ms=int((time.time() - t0) * 1000))


def _chunk_evidence(db: Session, docs: list[Document], c: DocumentChunk, sim: float, *, span: str | None = None,
                    primary: bool = False) -> Evidence:
    d = next(x for x in docs if x.id == c.document_id)
    boxes = c.boxes or []
    sp = None
    if span:
        i = c.text.find(span)
        sp = [i, i + len(span)] if i >= 0 else None
        lay = _page_layout(db, d.id, c.page_number)
        if lay:
            words = [w for l in lay.lines if c.line_start <= l.index <= c.line_end for w in l.words]
            found = locate_in(words, span)
            if found:
                boxes = boxes_to_json(found, c.page_number)
    return Evidence(d.id, d.original_filename, c.page_number, c.text, "chunk", round(sim, 3), boxes, sp, None, primary)


def _list_answer(db: Session, d: Document, name: str, fields: dict[str, ExtractedField], multi: bool, ev: list[Evidence]) -> list[str]:
    prefix = f"{d.original_filename} - " if multi else ""
    lines: list[str] = []
    if name == "form_fields":
        ff = [f for f in d.fields if f.group == "form_field"] + [fields[k] for k in ("full_name", "date_of_birth", "national_id", "email", "phone") if k in fields and fields[k].value]
        seen = set()
        for f in ff:
            if f.label.lower() in seen:
                continue
            seen.add(f.label.lower())
            lines.append(f"{prefix}{f.label}")
            ev.append(_field_evidence(d, f))
        return lines
    f = fields.get(name)
    if not f or not f.value:
        return []
    if name == "courses":
        for it in f.items or []:
            lines.append(f"{prefix}{it.get('code') + ' - ' if it.get('code') else ''}{it['title']} (credits {it.get('credits', '?')}, grade {it.get('grade', '?')})")
        ev.append(_field_evidence(d, f))
    else:
        items = f.items or [{"value": v} for v in f.value.split("; ")]
        for it in items:
            lines.append(f"{prefix}{it['value']}" + (f" (page {it['page']})" if it.get("page") else ""))
        ev.append(_field_evidence(d, f))
    return lines


def suggested_questions(doc: Document) -> list[str]:
    have = {f.name for f in doc.fields if f.value}
    cat = doc.document_type or "other"
    cand: list[tuple[str, str | None]] = []
    if cat == "invoice":
        cand = [("What is the total amount?", "total_amount"), ("Who issued the invoice?", "seller_name"),
                ("What is the due date?", "due_date"), ("What is the invoice number?", "invoice_number"),
                ("Who is the invoice billed to?", "buyer_name")]
    elif cat in ("academic_transcript", "university_document"):
        cand = [("What is the student's GPA?", "gpa"), ("Which courses are listed?", "courses"),
                ("What academic term does this document belong to?", "academic_term"),
                ("What is the student's name?", "student_name"), ("Which university issued this?", "university_name")]
    elif cat == "certificate":
        cand = [("Who is the recipient of this certificate?", "recipient_name"), ("Who issued this document?", "issuing_organization"),
                ("When was this document issued?", "issue_date"), ("When does it expire?", "expiration_date")]
    elif cat == "form":
        cand = [("What is the applicant's full name?", "full_name"), ("What is the date of birth?", "date_of_birth"),
                ("What are the main requirements in this form?", None), ("What is the email address?", "email")]
    elif cat == "business_document":
        cand = [("What is the reference number?", "reference_number"), ("Which organizations are mentioned?", "organizations")]
    out = [q for q, f in cand if f is None or f in have][:4]
    out.append("What is this document about?")
    if "dates" in have:
        out.append("List the important dates.")
    return out[:6]
