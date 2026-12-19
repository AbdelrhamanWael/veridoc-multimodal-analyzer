"""Question answering over processed documents.

Evidence-first routing (every path returns evidence with page references; nothing is generated that is not in the document):
  1. summary intent - rebuilt claim by claim from the CURRENT field values; each claim cites its own field/page/boxes
  2. list intent    - dates, courses, amounts, organisations, form fields, sections
  3. field intent   - the question asks for a known extracted field (uses the current, possibly user-corrected value). If the
                      question could mean several fields, a concise clarification is returned instead of picking the first one.
  4. hybrid retrieval (dense MiniLM + lexical overlap) + extractive transformer QA (DistilBERT-SQuAD) with abstention gates
The SQuAD model has no "no answer" output. Abstention therefore uses (a) question->passage similarity, (b) the span's own
model score, (c) a question-type check, (d) a key-term support check, (e) OCR quality of the page and (f) agreement between
passages. The reported `score` is the MODEL's span score: it is not a probability that the answer is correct, and the
thresholds are hand-set (see evaluation docs), not calibrated on independent labelled data. "Answered" never means "correct"."""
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
from app.services.summarizer import current_claims, join_claims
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
    field_label: str | None = None
    claim: str | None = None            # the summary claim this evidence supports
    corrected: bool = False             # field evidence only: the value is a user correction
    original_value: str | None = None   # what the document itself says, when it was corrected
    ocr_quality: float | None = None    # OCR quality of the supporting text (kept separate from any confidence)
    extraction_method: str | None = None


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
    abstain_code: str | None = None     # why no answer: no_document | no_related_passage | low_model_score | type_mismatch |
                                        # unsupported_terms | low_ocr_quality | conflicting_evidence | needs_clarification
    uses_correction: bool = False       # the answer relies on a value the user corrected
    clarification: list[str] | None = None  # suggested concrete questions when the question was ambiguous
    score_kind: str = "model_span_score"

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
    (["total_amount"], [r"\btotal\b", r"amount due", r"amount payable", r"\bpayable\b", r"balance due", r"how much (?:is|do|does|must|should|to)", r"grand total", r"amount to pay"],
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
      r"effective date"], ["When was this document issued?", "What is the date of the document?"]),
    (["reference_number"], [r"reference (?:number|no)", r"\bref\b"], ["What is the reference number?"]),
    (["certificate_number"], [r"(?:certificate|credential|serial|licen[cs]e) (?:number|no\b|#|id)"], ["What is the certificate number?"]),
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

DATE_FIELDS = ("invoice_date", "due_date", "issue_date", "expiration_date", "date_of_birth", "effective_date")
GENERIC_DATE_Q = re.compile(r"^\s*(?:what(?:'s| is| was)|which)\s+(?:is\s+)?the\s+date\s*\??\s*$", re.I)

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


@dataclass
class IntentMatch:
    index: int
    fields: list[str]      # candidate field names present in the document (priority order)
    how: str               # pattern | embedding
    span: tuple[int, int]  # where the trigger sits in the question (pattern matches)


def match_intents(question: str, available: dict[str, ExtractedField], *, use_embeddings: bool = True) -> list[IntentMatch]:
    """All field intents the question points at. Intents whose trigger overlaps a longer trigger are dropped (the longer, more
    specific phrase wins: "date of birth" beats "what is the date"). Several remaining intents on separate parts of the question
    ("total tax") mean the question is ambiguous - the caller asks which one is meant instead of taking the first."""
    q = question.lower()
    found: list[IntentMatch] = []
    for i, (fields, rxs, _) in enumerate(INTENTS):
        best: tuple[int, int] | None = None
        for rx in rxs:
            for m in re.finditer(rx, q):
                if m.end() > m.start() and (best is None or m.end() - m.start() > best[1] - best[0]):
                    best = (m.start(), m.end())
        if best:
            present = [f for f in fields if f in available and available[f].value]
            if present:
                found.append(IntentMatch(i, present, "pattern", best))
    kept = [a for a in found if not any(b is not a and b.span[0] <= a.span[0] and a.span[1] <= b.span[1]
                                          and (b.span[1] - b.span[0]) > (a.span[1] - a.span[0]) for b in found)]
    # overlapping (not nested) triggers: keep the longer one
    out: list[IntentMatch] = []
    for a in sorted(kept, key=lambda x: -(x.span[1] - x.span[0])):
        if all(a.span[1] <= b.span[0] or b.span[1] <= a.span[0] for b in out):
            out.append(a)
    if out:
        return sorted(out, key=lambda x: x.span[0])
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
                    return [IntentMatch(i, present, "embedding", (0, 0))]
        except Exception:
            pass
    return []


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


_NUMBER_WORDS = re.compile(r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|"
                           r"eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|dozen|half|"
                           r"single|double|twice)\b", re.I)


def _type_ok(question: str, span: str, passage: str = "") -> bool:
    q = question.lower()
    if "  " in span.strip():  # a span that runs across table cells (wide gaps) is not an answer
        return False
    if _MONEY_Q.search(q) and not (_CURRENCY.search(span) or _CURRENCY.search(passage)):
        return False
    if re.search(r"^\s*when\b|\bwhat (?:date|year|day)\b|\bwhich (?:date|year)\b", q):
        return bool(re.search(DATE_RE, span) or re.search(r"\b(?:19|20)\d{2}\b", span))
    if re.search(r"\bhow (?:much|many)\b|\bamount\b|\bprice\b|\bcost\b|\bfee\b|\bnumber of\b", q):
        return bool(re.search(r"\d", span) or _NUMBER_WORDS.search(span))
    if re.search(r"^\s*who\b|\bwhose\b|\bwhich (?:company|organi[sz]ation|university|person)\b", q):
        return bool(re.search(r"[A-Z][a-z]+|[A-Z]{3,}", span)) and not re.fullmatch(r"[\d\W]+", span)
    return True


def _content_terms(q: str) -> set[str]:
    from app.utils.text import STOPWORDS
    return {_stem(w) for w in re.findall(r"[a-z0-9]+", q.lower()) if len(w) > 2 and w not in STOPWORDS and w not in _GENERIC}


def _is_followup(q: str) -> bool:
    """A follow-up is a fragment that cannot stand alone: an explicit continuation ("and ...", "what about ..."), a very short
    fragment with at most one content word, or a short question that refers back with a pronoun and has little content of its
    own. A complete question ("Which airline operated the flight?") is NOT a follow-up: prepending the previous question to it
    pulls an unrelated passage into retrieval and defeats abstention."""
    words = q.split()
    own = len(_content_terms(q))
    if re.match(r"^\s*(?:and|what about|how about|also|then)\b", q, re.I):
        return True
    if len(words) <= 3 and own <= 1:
        return True
    return bool(re.search(r"\b(?:it|its|that|this one|those|them|he|she|they)\b", q, re.I) and len(words) <= 9 and own <= 2)


def _page_layout(db: Session, doc_id: str, page: int) -> PageLayout | None:
    p = db.query(DocumentPage).filter_by(document_id=doc_id, page_number=page).first()
    if p is None or not p.layout:
        return None
    return PageLayout.from_json(p.layout)


def _page_ocr(db: Session, doc_id: str, page: int) -> float | None:
    """Mean OCR word confidence (0-100) of a page; None for native text pages (no OCR involved)."""
    return db.query(DocumentPage.ocr_confidence).filter_by(document_id=doc_id, page_number=page).scalar()


LOW_OCR_PAGE = 50.0  # below this mean word confidence the passage is too poorly read to answer from


def _norm(v: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (v or "").lower())


def _field_evidence(doc: Document, f: ExtractedField, *, claim: str | None = None) -> Evidence:
    return Evidence(doc.id, doc.original_filename, f.source_page or 1, f.supporting_text or (f.value or ""), "field",
                    None, f.boxes or [], field_name=f.name, primary=True, field_label=f.label, claim=claim,
                    corrected=bool(f.is_edited), original_value=f.original_value if f.is_edited else None,
                    ocr_quality=f.ocr_quality, extraction_method=f.extraction_method)


def _field_answer(d: Document, f: ExtractedField, multi: bool, t0: float, how: str) -> Answer:
    val = f"{d.original_filename}: {f.value}" if multi else f.value
    if f.is_edited:
        reason = (f"Answered from the extracted field '{f.label}', whose value was corrected by the user"
                  + (f"; the document itself reads '{f.original_value}'." if f.original_value else "; the document had no value for it."))
    else:
        reason = f"Answered from the extracted field '{f.label}' ({f.extraction_method})."
        if f.state == "ambiguous" and f.alternatives:
            reason += " The document gives other candidate values for it: " + "; ".join(map(str, f.alternatives[:3])) + "."
        elif f.state == "low_quality":
            reason += " The supporting text was read with low quality, so check the value against the page."
    return Answer(val, True, "extracted-field", "fact", None, None, [_field_evidence(d, f)], reason=reason,
                  elapsed_ms=int((time.time() - t0) * 1000), uses_correction=bool(f.is_edited))


def _clarify(question: str, options: list[tuple[str, str]], t0: float) -> Answer:
    """options: (field label, concrete question). Asked instead of silently taking the first matching field."""
    labels = [l for l, _ in options]
    text = "That could refer to more than one thing in this document: " + ", ".join(labels[:-1]) + (" or " if len(labels) > 1 else "") \
        + labels[-1] + ". Which one do you mean?"
    return Answer(text, False, "clarification", "fact", None, None, [], reason="The question matches several fields, so none was picked.",
                  elapsed_ms=int((time.time() - t0) * 1000), abstain_code="needs_clarification", clarification=[q for _, q in options])


def _sentence_evidence(db: Session, d: Document, text: str) -> list[Evidence]:
    """Evidence for an extractive summary: each summary sentence is tied to the chunk (page + boxes) it was copied from."""
    from app.utils.text import sentences
    out: list[Evidence] = []
    chunks = list(d.chunks)
    for sent in sentences(text):
        key = re.sub(r"\s+", " ", sent).strip()
        for c in chunks:
            if key and key in re.sub(r"\s+", " ", c.text):
                e = _chunk_evidence(db, [d], c, 1.0, span=sent.strip(), primary=True)
                e.kind, e.score, e.claim = "summary", None, sent.strip()
                out.append(e)
                break
    return out


def _summary_answer(db: Session, docs: list[Document], t0: float) -> Answer | None:
    lines: list[str] = []
    ev: list[Evidence] = []
    corrected = False
    for d in docs:
        claims = current_claims(d) if d.fields else None
        fmap = {f.name: f for f in d.fields}
        if claims:  # rebuilt from the CURRENT values: a stale stored summary can never be quoted after a correction
            text = join_claims(claims)
            for _, ctext, names in claims:
                for n in names:
                    f = fmap.get(n)
                    if f is not None and f.value:
                        ev.append(_field_evidence(d, f, claim=ctext))
                        corrected = corrected or bool(f.is_edited)
        elif d.summary:
            text = d.summary
            ev += _sentence_evidence(db, d, text)
        else:
            continue
        lines.append(text if len(docs) == 1 else f"{d.original_filename}: {text}")
    if not lines:
        return None
    reason = "Summary rebuilt claim by claim from the current field values; each claim cites its own field." \
        if ev and ev[0].kind == "field" else "Extractive summary; each sentence cites the passage it was copied from."
    if corrected:
        reason += " It includes at least one value corrected by the user."
    return Answer("\n".join(lines), True, "summary", "summary", None, None, ev, reason=reason,
                  elapsed_ms=int((time.time() - t0) * 1000), uses_correction=corrected)


def _resolve_correction(docs: list[Document], span_text: str) -> ExtractedField | None:
    """The passage still shows the ORIGINAL value of a field the user later corrected: the corrected value must win."""
    key = _norm(span_text)
    if not key:
        return None
    for d in docs:
        for f in d.fields:
            if f.is_edited and f.value and f.original_value and _norm(f.original_value) == key:
                return f
    return None


# ----------------------------------------------------------------------------- engine
def answer_question(db: Session, doc_ids: list[str], question: str, history: list[tuple[str, str]] | None = None,
                    *, use_embeddings: bool = True, thresholds: dict | None = None, use_intents: bool = True) -> Answer:
    t0 = time.time()
    s = get_settings()
    th = {"retrieval": s.retrieval_min_similarity, "qa": s.qa_min_score, **(thresholds or {})}
    question = question.strip()

    def ms() -> int:
        return int((time.time() - t0) * 1000)

    docs = [d for d in (db.get(Document, i) for i in doc_ids) if d is not None and d.status == "completed"]
    if not docs:
        return Answer(None, False, "none", "fact", None, None, [], "No processed document is available to answer from.",
                      abstain_code="no_document")
    # a previous question is added to retrieval ONLY when this one cannot stand alone
    prev_q = next((t for r, t in reversed(history or []) if r == "user"), None)
    retrieval_q = f"{prev_q} {question}" if prev_q and _is_followup(question) else question

    fields_by_doc = {d.id: {f.name: f for f in d.fields} for d in docs}

    # 1. summary
    if use_intents and SUMMARY_RX.search(question):
        a = _summary_answer(db, docs, t0)
        if a:
            return a

    # 2. list intents
    if use_intents and LIST_TRIGGER.search(question):
        for name, rxs in LIST_INTENTS:
            if any(re.search(rx, question, re.I) for rx in rxs):
                out_lines, ev = [], []
                for d in docs:
                    out_lines += _list_answer(db, d, name, fields_by_doc[d.id], len(docs) > 1, ev)
                if out_lines:
                    return Answer("\n".join(out_lines), True, "list", "list", None, None, ev,
                                  reason="Listed from the extracted " + name.replace("_", " ") + " with their pages.", elapsed_ms=ms())

    # 3. field intent (single answer per document; ambiguity is asked about, never guessed)
    pending = None
    for d in (docs if use_intents else []):
        flds = fields_by_doc[d.id]
        if GENERIC_DATE_Q.match(question):
            dated = [flds[k] for k in DATE_FIELDS if k in flds and flds[k].value]
            if len({_norm(f.value) for f in dated}) >= 2:
                return _clarify(question, [(f.label.lower(), f"What is the {f.label.lower()}?") for f in dated], t0)
            if len(dated) == 1:  # a bare "what is the date?" with exactly one date field is not ambiguous
                return _field_answer(d, dated[0], len(docs) > 1, t0, "pattern")
        ms_ = match_intents(question, flds, use_embeddings=use_embeddings)
        if len(ms_) > 1:
            opts = []
            for m in ms_:
                f = flds[m.fields[0]]
                opts.append((f.label.lower(), f"What is the {f.label.lower()}?"))
            return _clarify(question, opts, t0)
        if ms_:
            m = ms_[0]
            if len({_norm(flds[n].value) for n in m.fields}) > 1:  # several fields of this intent hold different values
                return _clarify(question, [(flds[n].label.lower(), f"What is the {flds[n].label.lower()}?") for n in m.fields], t0)
            if m.how == "embedding":
                pending = (d, flds, m)  # paraphrase match only: must be corroborated by retrieval below
                break
            return _field_answer(d, flds[m.fields[0]], len(docs) > 1, t0, m.how)

    # 4. hybrid retrieval + extractive QA
    chunk_rows: dict[tuple[str, int], DocumentChunk] = {}
    for d in docs:
        for c in d.chunks:
            if c.embedding_ref is not None:
                chunk_rows[(d.id, c.embedding_ref)] = c
    texts = {k: c.text for k, c in chunk_rows.items()}
    qv = get_embedder().encode([retrieval_q])[0]
    hits = rs.search([d.id for d in docs], qv, s.retrieval_top_k, question=retrieval_q, texts=texts)
    if not hits:
        return Answer(None, False, "none", "span", None, None, [], "The document has no searchable text.", ms(),
                      abstain_code="no_related_passage")
    top = hits[0]
    related = [_chunk_evidence(db, docs, chunk_rows[(h.document_id, h.row)], h.dense) for h in hits[:3] if (h.document_id, h.row) in chunk_rows]
    if top.dense < th["retrieval"]:
        return Answer(None, False, "transformer-qa", "span", None, round(top.dense, 3), related,
                      "No passage in the document is semantically related to the question.", ms(), abstain_code="no_related_passage")
    qa = get_qa()
    cands: list[tuple] = []
    for h in hits[: s.qa_contexts]:
        c = chunk_rows.get((h.document_id, h.row))
        if c is None:
            continue
        span = qa.answer(question, c.text)
        if span is None or not _type_ok(question, span.text, c.text):
            continue
        cands.append((span, c, h))
    supported = [x for x in cands if question_support(question, x[1].text) > 0.0 or x[2].dense >= SUPPORT_BYPASS_SIMILARITY]
    # an embedding-matched field intent is only trusted when the document text corroborates it
    if pending is not None:
        pd, pf, pm = pending
        fld = pf[pm.fields[0]]
        for sp_, _c, _h in cands:
            if _norm(sp_.text) and (_norm(sp_.text) in _norm(fld.value) or _norm(fld.value) in _norm(sp_.text)):
                return _field_answer(pd, fld, len(docs) > 1, t0, "embedding")
    best = max(supported or cands, key=lambda x: x[0].score) if cands else None
    if best is None or best[0].score < th["qa"]:
        code = "type_mismatch" if best is None else "low_model_score"
        return Answer(None, False, "transformer-qa", "span", round(best[0].score, 3) if best else None, round(top.dense, 3),
                      related, "No passage contains a span of the kind the question asks for." if best is None else
                      "The model's span score for the best candidate is below the threshold.", ms(), abstain_code=code)
    span, chunk, hit = best
    # support checks: the span must be inside the cited chunk and the passage must share the question's key terms
    if chunk.text.find(span.text) < 0:
        return Answer(None, False, "transformer-qa", "span", round(span.score, 3), round(hit.dense, 3), related,
                      "The candidate answer is not contained in its cited passage.", ms(), abstain_code="unsupported_terms")
    if question_support(question, chunk.text) == 0.0 and hit.dense < SUPPORT_BYPASS_SIMILARITY:
        return Answer(None, False, "transformer-qa", "span", round(span.score, 3), round(hit.dense, 3), related,
                      "None of the question's key terms appear in the best-matching passage, so no answer is given.", ms(),
                      abstain_code="unsupported_terms")
    q = _page_ocr(db, chunk.document_id, chunk.page_number)
    if q is not None and q < LOW_OCR_PAGE:
        return Answer(None, False, "transformer-qa", "span", round(span.score, 3), round(hit.dense, 3), related,
                      f"The page holding the best passage was read with low OCR quality ({q:.0f}/100), so no answer is given.", ms(),
                      abstain_code="low_ocr_quality")
    # conflicting evidence: another passage gives a clearly different answer of similar model score
    for sp2, c2, h2 in cands:
        if c2 is not chunk and sp2.score >= max(th["qa"], 0.85 * span.score) and _norm(sp2.text) != _norm(span.text) \
                and _norm(sp2.text) not in _norm(span.text) and _norm(span.text) not in _norm(sp2.text):
            e1 = _chunk_evidence(db, docs, chunk, hit.dense, span=span.text, primary=True)
            e2 = _chunk_evidence(db, docs, c2, h2.dense, span=sp2.text)
            return Answer(None, False, "transformer-qa", "span", round(span.score, 3), round(hit.dense, 3), [e1, e2],
                          f"Two passages give different answers ('{span.text.strip()}' and '{sp2.text.strip()}'), so none is chosen.",
                          ms(), abstain_code="conflicting_evidence")
    fixed = _resolve_correction(docs, span.text)
    if fixed is not None:  # the passage shows the original value of a field the user corrected: the correction wins
        d = next(x for x in docs if x.id == fixed.document_id)
        a = _field_answer(d, fixed, len(docs) > 1, t0, "correction")
        a.score, a.retrieval_score = round(span.score, 3), round(hit.dense, 3)
        return a
    ev = _chunk_evidence(db, docs, chunk, hit.dense, span=span.text, primary=True)
    ev.ocr_quality = None if q is None else round(q / 100.0, 2)
    others = [e for e in related if not (e.page == ev.page and e.text == ev.text)]
    return Answer(span.text.strip(" ,;"), True, "transformer-qa", "span", round(span.score, 3), round(hit.dense, 3),
                  [ev] + others[:2], reason="Extractive answer span selected by the QA model from the retrieved passage. The score is the "
                  "model's span score, not a probability that the answer is correct.", elapsed_ms=ms())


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
            lines.append(f"{prefix}{it.get('code') + ' - ' if it.get('code') else ''}{it['title']} (credits {it.get('credits') or '?'}, grade {it.get('grade') or 'unreadable'})")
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
