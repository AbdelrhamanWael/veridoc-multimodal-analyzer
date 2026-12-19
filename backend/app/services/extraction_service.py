"""Layout-aware structured information extraction.

Every field carries: value, confidence, source page, supporting OCR text, extraction method and the boxes of
the value in the original document. A missing field is returned with value=None (never invented).

Confidence is a documented HEURISTIC, not a calibrated probability:
    confidence = strategy_weight * ocr_factor
where strategy_weight reflects how the value was found (label on the same line/cell > right-hand cell > cell
below > header heuristics > fallback patterns) and ocr_factor is the mean OCR word confidence of the value words
(1.0 for native PDF text). Transformer-QA fallbacks use 0.8 * the model's own span probability.

OCR quality is kept separate from that heuristic: `ocr_quality` is only the mean OCR word confidence (0..1) of the words that
support the value. `state` says what kind of result this is: extracted | low_quality | ambiguous | missing.
Table and list confidence is computed from the rows/words that actually support the value, never from another page.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from app.services.layout import Box, Line, PageLayout, Word, boxes_to_json, line_cells, locate_in, union
from app.utils.text import (DATE_RE, PLACEHOLDER_RE, is_placeholder, strip_placeholders, EMAIL_RE, MONEY_RE, ORG_RE, PHONE_RE, clean_value, detect_currency,
                            keyword_counts, slugify)

log = logging.getLogger(__name__)

# ----------------------------------------------------------------------------- value patterns
V_TEXT = r"(?P<v>[^\s].{1,120})"
V_NAME = r"(?P<v>(?-i:[A-Z][A-Za-z.'’-]+(?:\s+[A-Z][A-Za-z.'’-]+){1,4}))"
V_ID = r"(?P<v>(?=[A-Za-z0-9/_.-]*\d)[A-Za-z0-9][A-Za-z0-9/_.-]{2,28})"
V_DATE = rf"(?P<v>{DATE_RE})"
V_MONEY = rf"(?P<v>{MONEY_RE})"
V_NUM = r"(?P<v>\d{1,3}(?:[.,]\d{1,3})?)"
LABELISH = re.compile(r"^(?:invoice|date|due|total|sub|tax|qty|quantity|description|amount|price|unit|phone|email|e-mail|name|id|no\.?|number|ref|bill|issued|payment|item)\b", re.I)
LEAD = re.compile(r"^(?:\s*(?:is|are|was|of|on|:|=|-|–|—|#|\.)\s*)+", re.I)

W_SAME, W_RIGHT, W_BELOW, W_PHRASE, W_HEADER, W_LARGEST = 0.95, 0.93, 0.85, 0.88, 0.80, 0.55
# Words that name a section or a column, never the value of a field ("VENDOR INFORMATION" must not yield a seller "INFORMATION").
GENERIC_VALUES = {"information", "info", "details", "detail", "name", "address", "description", "section", "contact", "notes", "data", "date"}
# a bare number cell (a rate or a quantity) that sits between a label and its amount: "Taxes (%)   12   37.92"
BARE_NUMBER = re.compile(r"^\d+(?:\.\d+)?\s*%?$")
# an amount that carries a currency marker or two decimals (a bare "12" is a rate, not an amount)
V_AMOUNT = r"(?P<v>(?:(?:[A-Z]{3})\s?|[$€£]\s?)\d[\d,]*(?:\.\d{1,2})?|\d[\d,]*\.\d{2})"


def _caption_texts_ok(cells: list[list[Word]]) -> bool:
    texts = [" ".join(w.text for w in c) for c in cells]
    return len(texts) >= 2 and all(t.isupper() and not any(ch.isdigit() for ch in t) and not t.rstrip().endswith(":") for t in texts)


@dataclass
class FieldResult:
    name: str
    label: str
    value: str | None = None
    confidence: float | None = None
    page: int | None = None
    supporting: str | None = None
    method: str = "not-found"
    boxes: list[dict] = field(default_factory=list)
    group: str = "core"
    items: list | None = None
    ocr_quality: float | None = None
    state: str = "missing"
    alternatives: list | None = None


LOW_OCR = 0.60      # supporting words read worse than this -> state "low_quality"
LOW_CONF = 0.50     # heuristic confidence below this -> state "low_quality"


def _state(value: str | None, conf: float | None, ocr: float | None, alts: list | None) -> str:
    if not value:
        return "missing"
    if alts:
        return "ambiguous"
    if (ocr is not None and ocr < LOW_OCR) or (conf is not None and conf < LOW_CONF):
        return "low_quality"
    return "extracted"


@dataclass
class Hit:
    value: str
    words: list[Word]
    page: int
    line: int
    strategy: str
    weight: float
    support: str
    rank: int = 0
    alts: list[str] = field(default_factory=list)  # other distinct values found by the same label rank (ambiguity)


class Ctx:
    """Per-document lookup helpers over page layouts."""

    def __init__(self, layouts: list[PageLayout]):
        self.layouts = layouts
        self._cells: dict[tuple[int, int], list[list[Word]]] = {}

    def is_caption_row(self, lay: PageLayout, li: int) -> bool:
        """A row of small printed captions ("VENDOR NAME | SALES PERSON") sitting above a row of larger values.
        The values are on the row below, so a caption must never be read as the value of its neighbour."""
        if li + 1 >= len(lay.lines) or not _caption_texts_ok(self.cells(lay, li)):
            return False
        h, nh = lay.lines[li].box[3] - lay.lines[li].box[1], lay.lines[li + 1].box[3] - lay.lines[li + 1].box[1]
        return nh > 0 and h <= 0.88 * nh

    def cells(self, lay: PageLayout, li: int) -> list[list[Word]]:
        key = (lay.page_number, li)
        if key not in self._cells:
            self._cells[key] = line_cells(lay, lay.lines[li])
        return self._cells[key]

    @staticmethod
    def ctext(cell: list[Word]) -> str:
        return " ".join(w.text for w in cell)

    @staticmethod
    def words_for_span(cell: list[Word], s: int, e: int) -> list[Word]:
        out, pos = [], 0
        for w in cell:
            ws, we = pos, pos + len(w.text)
            if we > s and ws < e:
                out.append(w)
            pos = we + 1
        return out

    def _match(self, text: str, value_re: str, cell: list[Word]):  # noqa: ANN202
        m = re.match(value_re, text, re.I)
        if not m:
            return None
        gs, ge = (m.start("v"), m.end("v")) if "v" in m.re.groupindex else (m.start(), m.end())
        val = clean_value(text[gs:ge])
        if not val or val.lower() in GENERIC_VALUES:  # keep scanning: "VENDOR INFORMATION" is a header, not a seller
            return None
        return val, self.words_for_span(cell, gs, ge) or cell

    def value_after(self, lay: PageLayout, li: int, ci: int, ctext: str, end: int, value_re: str, below: bool) -> Hit | None:
        cells = self.cells(lay, li)
        line = lay.lines[li]
        rest = LEAD.sub("", ctext[end:]).lstrip()
        if rest.strip():
            r = self._match(rest, value_re, cells[ci])
            if r:
                off = end + (len(ctext[end:]) - len(rest))
                words = self.words_for_span(cells[ci], off, off + len(r[0]))
                return Hit(r[0], words or r[1], lay.page_number, li, "same", W_SAME, line.text)
        if ci + 1 < len(cells) and not self.is_caption_row(lay, li):
            rt = self.ctext(cells[ci + 1])
            # the neighbouring cell is another label (e.g. "Bill To:" next to "Invoice Number:"), not a value
            r = None if (rt.rstrip().endswith(":") or LABELISH.match(rt)) else self._match(rt, value_re, cells[ci + 1])
            if r:
                return Hit(r[0], r[1], lay.page_number, li, "right", W_RIGHT, line.text)
            if ci + 2 < len(cells) and BARE_NUMBER.match(rt.strip()):  # skip a rate/quantity cell: "Taxes (%)  12  37.92"
                r = self._match(self.ctext(cells[ci + 2]), value_re, cells[ci + 2])
                if r:
                    return Hit(r[0], r[1], lay.page_number, li, "right", W_RIGHT, line.text)
        if below:
            x0 = min(w.box[0] for w in cells[ci])
            x1 = max(w.box[2] for w in cells[ci])
            for lj in (li + 1, li + 2):
                if lj >= len(lay.lines):
                    break
                if self.is_caption_row(lay, lj):  # captions label the row below them; they are not values
                    continue
                for cj, cell in enumerate(self.cells(lay, lj)):
                    cx0, cx1 = min(w.box[0] for w in cell), max(w.box[2] for w in cell)
                    overlap = min(x1, cx1) - max(x0, cx0)
                    if overlap <= 0 and abs(cx0 - x0) > 0.03:
                        continue
                    ct = self.ctext(cell)
                    if ct.rstrip().endswith(":"):
                        continue
                    r = self._match(ct, value_re, cell)
                    if r:
                        return Hit(r[0], r[1], lay.page_number, lj, "below", W_BELOW,
                                   f"{line.text}\n{lay.lines[lj].text}")
        return None

    def scan(self, labels: list[str], value_re: str, *, below: bool = True, pick: str = "first",
             min_line: int = 0) -> Hit | None:
        """First label rank that yields any hit wins; within a rank take the first (or last) occurrence."""
        for rank, lab in enumerate(labels):
            rx = re.compile(lab, re.I)
            hits: list[Hit] = []
            for lay in self.layouts:
                for li, line in enumerate(lay.lines):
                    if li < min_line and lay.page_number == 1:
                        continue
                    cells = self.cells(lay, li)
                    for ci, cell in enumerate(cells):
                        ct = self.ctext(cell)
                        for m in rx.finditer(ct):
                            h = self.value_after(lay, li, ci, ct, m.end(), value_re, below)
                            if h:
                                h.rank = rank
                                hits.append(h)
            if hits:
                chosen = hits[-1] if pick == "last" else hits[0]
                if pick != "last":
                    norm = lambda v: re.sub(r"\s+", " ", v).strip().lower()  # noqa: E731
                    seen = {norm(chosen.value)}
                    for h in hits:
                        if norm(h.value) not in seen:
                            seen.add(norm(h.value))
                            chosen.alts.append(h.value)
                return chosen
        return None

    def phrase(self, pattern: str, *, flags: int = re.I, max_line: int | None = None) -> Hit | None:
        """Find a self-contained phrase (no label) inside any cell."""
        rx = re.compile(pattern, flags)
        for lay in self.layouts:
            for li, line in enumerate(lay.lines):
                if max_line is not None and li >= max_line and lay.page_number == 1:
                    break
                for ci, cell in enumerate(self.cells(lay, li)):
                    ct = self.ctext(cell)
                    m = rx.search(ct)
                    if m:
                        gs, ge = (m.start("v"), m.end("v")) if "v" in rx.groupindex else (m.start(), m.end())
                        val = clean_value(ct[gs:ge])
                        words = self.words_for_span(cell, gs, ge) or cell
                        return Hit(val, words, lay.page_number, li, "phrase", W_PHRASE, line.text)
        return None

    def all_phrases(self, pattern: str, flags: int = 0) -> list[Hit]:
        rx = re.compile(pattern, flags)
        out: list[Hit] = []
        for lay in self.layouts:
            for li, line in enumerate(lay.lines):
                for ci, cell in enumerate(self.cells(lay, li)):
                    ct = self.ctext(cell)
                    for m in rx.finditer(ct):
                        gs, ge = (m.start("v"), m.end("v")) if "v" in rx.groupindex else (m.start(), m.end())
                        out.append(Hit(clean_value(ct[gs:ge]), self.words_for_span(cell, gs, ge) or cell,
                                       lay.page_number, li, "phrase", W_PHRASE, line.text))
        return out

    def layout(self, page: int) -> PageLayout:
        return next(l for l in self.layouts if l.page_number == page)


def _result(name: str, label: str, hit: Hit | None, *, group: str = "core", weight: float | None = None,
            method: str | None = None, post=None) -> FieldResult:  # noqa: ANN001
    if hit is None or is_placeholder(hit.value) or hit.value.strip().lower() in GENERIC_VALUES:  # report "not found", never guess
        return FieldResult(name, label, group=group, state="missing")
    value = post(hit.value) if post else hit.value
    ocr = sum(w.conf for w in hit.words) / max(len(hit.words), 1) / 100.0
    conf = round((weight if weight is not None else hit.weight) * max(0.3, min(1.0, ocr)), 2)
    alts = [a for a in hit.alts if a and not is_placeholder(a)][:4] or None
    boxes = [union([w.box for w in hit.words])] if hit.words else []
    # one box per line the value spans
    by_line: dict[int, list[Box]] = {}
    for w in hit.words:
        by_line.setdefault(w.line, []).append(w.box)
    boxes = [union(b) for _, b in sorted(by_line.items())] or boxes
    return FieldResult(name, label, value, conf, hit.page, hit.support, method or f"label-{hit.strategy}",
                       boxes_to_json(boxes, hit.page), group, ocr_quality=round(max(0.0, min(1.0, ocr)), 2),
                       state=_state(value, conf, ocr, alts), alternatives=alts)


# ----------------------------------------------------------------------------- field specs
def _money_post(v: str) -> str:
    return re.sub(r"\s+", " ", v).strip()


def _first_lines(ctx: Ctx, n: int = 12) -> list[tuple[PageLayout, int, Line]]:
    lay = ctx.layouts[0]
    return [(lay, i, lay.lines[i]) for i in range(min(n, len(lay.lines)))]


def _header_org(ctx: Ctx, skip: re.Pattern | None = None) -> Hit | None:
    """Organisation-looking text in the first lines of page 1, else the tallest header line."""
    rx = re.compile(ORG_RE)
    for lay, i, line in _first_lines(ctx):
        for ci, cell in enumerate(ctx.cells(lay, i)):
            ct = ctx.ctext(cell)
            m = rx.search(ct)
            if m and not (skip and skip.search(ct)):
                return Hit(clean_value(m.group(0)), ctx.words_for_span(cell, m.start(), m.end()) or cell,
                           lay.page_number, i, "header", W_HEADER, line.text)
    return None


def _tallest_header(ctx: Ctx, skip: re.Pattern) -> Hit | None:
    cand = [(l.box[3] - l.box[1], i, l) for lay, i, l in _first_lines(ctx, 8) if not skip.search(l.text)
            and len(l.text.split()) <= 8]
    if not cand:
        return None
    _, i, l = max(cand, key=lambda c: c[0])
    cells = ctx.cells(ctx.layouts[0], i)
    cell = max(cells, key=lambda c: sum(len(w.text) for w in c))
    return Hit(clean_value(ctx.ctext(cell)), cell, ctx.layouts[0].page_number, i, "largest", W_LARGEST, l.text)


def extract_invoice(ctx: Ctx) -> list[FieldResult]:
    r: list[FieldResult] = []
    r.append(_result("invoice_number", "Invoice number", ctx.scan(
        [r"invoice\s*(?:no\.?|number|num\.?|#|id)", r"\binv\.?\s*(?:no\.?|number|#)", r"(?:bill|document|receipt)\s*(?:no\.?|number|#)",
         r"purchase\s*order\s*(?:no\.?|number|num\.?|#)", r"\bp\.?o\.?\s*(?:no\.?|number|#)"],
        V_ID) or ctx.phrase(r"(?P<v>\bINV[-/]?[A-Z0-9-]{3,})", flags=0)))
    r.append(_result("invoice_date", "Invoice date", ctx.scan(
        [r"invoice\s*date", r"date\s*of\s*invoice", r"date\s*of\s*issue", r"issue\s*date", r"\bissued(?:\s*on)?\b",
         r"(?<!due )(?<!due\s\s)(?<!payment )\bdate\b"], V_DATE)))
    r.append(_result("due_date", "Due date", ctx.scan(
        [r"due\s*date", r"payment\s*due(?:\s*date)?", r"\bdue\s*(?:on|by)\b", r"pay\s*by", r"\bdue\b"], V_DATE)))
    skip = re.compile(r"^(tax\s+)?invoice$|^bill\b|^receipt$", re.I)
    seller = ctx.scan([r"\b(?:seller|vendor|supplier|sold\s*by|billed\s*from|issued\s*by|remit\s*to)\b", r"^from\b"], V_TEXT)
    if seller is None:
        seller = _header_org(ctx, skip) or _tallest_header(ctx, skip)
    r.append(_result("seller_name", "Seller", seller,
                     method=None if seller is None or seller.strategy in ("same", "right", "below") else f"header-{seller.strategy}"))
    r.append(_result("buyer_name", "Buyer", ctx.scan(
        [r"bill(?:ed)?\s*to", r"sold\s*to", r"customer(?:\s*name)?", r"client(?:\s*name)?", r"\bbuyer\b", r"invoice\s*to"], V_TEXT)))
    r.append(_result("subtotal", "Subtotal", ctx.scan(
        [r"sub[\s-]*total", r"net\s*(?:amount|total)", r"total\s*before\s*tax"], V_MONEY, pick="last"), post=_money_post))
    r.append(_result("tax_amount", "Tax amount", ctx.scan(
        [r"(?:vat|tax(?:es)?|gst|sales\s*tax)(?:\s*\(?\s*(?:\d+(?:\.\d+)?)?\s*%\s*\)?)?"], V_AMOUNT, pick="last"), post=_money_post))
    total = ctx.scan([r"grand\s*total", r"total\s*(?:due|amount|payable)", r"amount\s*(?:due|payable)", r"balance\s*due",
                      r"(?<!sub)(?<!sub-)(?<!sub )\btotal\b(?!\s*(?:before|tax|credit))"], V_MONEY, pick="last")
    r.append(_result("total_amount", "Total amount", total, post=_money_post))
    cur_hit = None
    for fname in ("total_amount", "subtotal", "tax_amount"):
        f = next(x for x in r if x.name == fname)
        if f.value:
            code, explicit = detect_currency(f.value)
            if code:
                cur_hit = FieldResult("currency", "Currency", code, round(0.95 if explicit else 0.70, 2), f.page,
                                      f.supporting, "currency-code" if explicit else "currency-symbol", f.boxes,
                                      ocr_quality=f.ocr_quality, state="extracted")
                break
    r.append(cur_hit or FieldResult("currency", "Currency"))
    return r


_TERM = r"(?:Fall|Spring|Summer|Winter|Autumn)(?:\s+(?:Semester|Term))?\s+(?:20\d{2}(?:\s*[-/]\s*(?:20)?\d{2})?)"
_FACULTY = (r"(?P<v>\b(?i:Faculty|School|College|Department)\s+(?i:of)\s+(?-i:[A-Z][\w&-]*)"
            r"(?:\s+(?:(?i:and|&|of)\s+)?(?-i:[A-Z][\w-]*)){0,3})")
_UNIV = (r"(?P<v>(?-i:(?:[A-Z][\w&'-]*\s+){0,4})(?i:University|Institute of Technology|Institute|College|Academy)"
         r"(?:\s+(?i:of)\s+(?-i:[A-Z][\w-]*))?)")
ROW1 = re.compile(r"^(?P<code>[A-Za-z]{2,5}\s?-?\d{2,4}[A-Za-z]?)\s+(?P<title>.+?)\s+(?P<credits>\d(?:\.\d)?)\s+(?P<grade>[A-F][+\-]?|P|NP|W|I|S|U)(?:\s+(?P<points>\d(?:\.\d+)?))?\s*$")
# OCR fallback: code, title and credits were read but the grade is damaged ("A:", "Cc", "B."). The grade is kept only when the
# damaged token still is exactly a grade after stripping stray punctuation; otherwise it is left empty and flagged, never guessed.
ROW3 = re.compile(r"^(?P<code>[A-Za-z]{2,5}\s?-?\d{2,4}[A-Za-z]?)\s+(?P<title>[A-Za-z][A-Za-z &/,'.-]{3,60}?)\s+(?P<credits>\d(?:\.\d)?)(?:\s+(?P<junk>\S{1,3}(?:\s\S{1,2})?))?\s*$")
GRADE_OK = re.compile(r"^(?:[A-F][+\-]?|P|NP|W|I|S|U)$")
ROW2 = re.compile(r"^(?P<title>[A-Za-z][A-Za-z &/,'-]{3,60}?)\s+(?P<credits>\d(?:\.\d)?)\s+(?P<grade>[A-F][+\-]?)\s*$")


def extract_courses(ctx: Ctx) -> FieldResult:
    items, boxes, term, page = [], [], None, None
    term_rx = re.compile(_TERM, re.I)
    for lay in ctx.layouts:
        for line in lay.lines:
            flat = re.sub(r"\s+", " ", line.text).strip()
            flat = re.sub(r"^[^A-Za-z0-9]+|[\s|]+$", "", flat)  # stray rule marks / OCR debris at the line ends
            tm = term_rx.fullmatch(flat) or (term_rx.match(flat) if len(flat.split()) <= 4 else None)
            if tm:
                term = tm.group(0)
                continue
            m = ROW1.match(flat) or ROW2.match(flat)
            damaged = False
            if not m and lay.source == "ocr":
                m = ROW3.match(flat)
                damaged = m is not None
            if m and not re.match(r"^(code|course|subject)\b", flat, re.I):
                d = {k: v for k, v in m.groupdict().items() if v}
                if damaged:
                    junk = re.sub(r"[\s|:;.,'`~]+", "", d.pop("junk", "") or "")
                    d["grade"] = junk if GRADE_OK.match(junk) else None
                    d["grade_uncertain"] = d["grade"] is None
                d["code"] = d["code"].upper() if d.get("code") else None  # OCR often confuses letter case in codes
                d["term"] = term
                d["page"] = lay.page_number
                d["box"] = [round(v, 5) for v in line.box]
                d["text"] = flat                                   # the exact row text that supports this item
                d["ocr_quality"] = round(max(0.0, min(1.0, line.conf / 100.0)), 2)  # OCR quality of THIS row only
                items.append(d)
                boxes.append(line.box)
                page = page or lay.page_number
    if not items:
        return FieldResult("courses", "Courses", group="table")
    first = items[0]["page"]
    value = "; ".join(f"{i['title']} ({i.get('grade') or 'grade unreadable'})" for i in items)
    # confidence comes from the rows that were actually read as courses (their own OCR quality), never from page one's average
    row_q = sum(i["ocr_quality"] for i in items) / len(items)
    conf = round(0.90 * max(0.3, min(1.0, row_q)), 2)
    box_json = [b for it in items for b in boxes_to_json([tuple(it["box"])], it["page"])]
    return FieldResult("courses", "Courses", value, conf, first, "; ".join(f"{i['code'] or ''} {i['title']}".strip() for i in items[:3]) + " ...",
                       "table-rows", box_json, "table", items, ocr_quality=round(row_q, 2),
                       state=_state(value, conf, row_q, None))


def extract_university(ctx: Ctx, category: str) -> list[FieldResult]:
    r: list[FieldResult] = []
    name = ctx.scan([r"student\s*name", r"name\s*of\s*(?:the\s*)?student", r"^name\b", r"^applicant\b",
                     r"^student\s*:"], V_NAME)
    if name is None:
        name = ctx.phrase(r"(?:certif(?:y|ies)|confirms?|verif(?:y|ies))\s+that\s+" + V_NAME + r"(?=\s*[(,]|\s+is\b|\s+has\b|$)")
    r.append(_result("student_name", "Student name", name))
    r.append(_result("student_id", "Student ID", ctx.scan(
        [r"student\s*(?:id|no\.?|number|#|code)", r"\bid\s*(?:no\.?|number|#)", r"(?:registration|matric(?:ulation)?|seat)\s*(?:no\.?|number|#)"], V_ID)))
    uni = ctx.phrase(r"^" + _UNIV, flags=0, max_line=10)
    if uni is None:
        uni = ctx.phrase(_UNIV, flags=0)
    r.append(_result("university_name", "University", uni, method=None if uni is None else f"{uni.strategy}-pattern",
                     weight=W_HEADER if uni is not None and uni.line < 10 else W_PHRASE))
    fac = ctx.phrase(_FACULTY, flags=0) or ctx.scan([r"^faculty\b", r"^college\b", r"^school\b", r"^department\b"], V_TEXT)
    r.append(_result("faculty", "Faculty", fac))
    r.append(_result("academic_term", "Academic term", ctx.phrase(rf"(?P<v>{_TERM})") or ctx.scan(
        [r"\b(?:semester|term|academic\s*year)\b"], V_TEXT)))
    r.append(_result("gpa", "GPA", ctx.scan([r"(?:cumulative\s*)?\bgpa\b", r"\bcgpa\b", r"grade\s*point\s*average"], V_NUM)))
    if category == "academic_transcript":
        r.append(_result("credit_hours", "Total credit hours", ctx.scan(
            [r"total\s*credit(?:\s*hours)?", r"credits?\s*(?:earned|completed)", r"credit\s*hours"], V_NUM)))
    r.append(extract_courses(ctx))
    return r


def _prominent_name(ctx: Ctx) -> Hit | None:
    """Fallback when the cue phrase ("presented to" ...) is unreadable: the name-like line right under the title."""
    lay = ctx.layouts[0]
    for i, line in enumerate(lay.lines[:14]):
        if re.search(r"\b(?:certificate|diploma|award|achievement)\b", line.text, re.I):
            for j in range(i + 1, min(i + 5, len(lay.lines))):
                cell = max(ctx.cells(lay, j), key=lambda c: sum(len(w.text) for w in c))
                t = ctx.ctext(cell)
                if re.fullmatch(V_NAME.replace("(?P<v>", "(?:"), t):
                    return Hit(clean_value(t), cell, lay.page_number, j, "prominent", 0.6, f"{line.text}\n{lay.lines[j].text}")
            break
    return None


def extract_certificate(ctx: Ctx) -> list[FieldResult]:
    r: list[FieldResult] = []
    rec = ctx.scan(
        [r"this\s+is\s+to\s+certify\s+that", r"(?:proudly\s+)?presented\s+to", r"(?:is\s+)?(?:hereby\s+)?awarded\s+to",
         r"granted\s+to", r"conferred\s+upon", r"\brecipient(?:\s*name)?\b", r"certif(?:y|ies)\s+that"], V_NAME)
    rec = rec or _prominent_name(ctx)
    r.append(_result("recipient_name", "Recipient", rec, method=None if rec is None or rec.strategy != "prominent" else "layout-prominent-name"))
    org = ctx.scan([r"(?:issued|awarded|presented|granted|certified)\s*by", r"\bissuer\b", r"\bissuing\s*(?:organi[sz]ation|body|authority)\b"], V_TEXT)
    if org is None:
        org = _header_org(ctx)
    r.append(_result("issuing_organization", "Issuing organization", org,
                     method=None if org is None or org.strategy in ("same", "right", "below") else f"header-{org.strategy}"))
    title = ctx.phrase(r"(?P<v>\b(?:certificate|diploma|award|license|licence)\s+(?:of|in|for)\s+[A-Za-z]+(?:\s+[A-Za-z]+)?)", flags=re.I, max_line=14)
    if title is None:
        title = ctx.phrase(r"(?P<v>.*\bcertificate\b.*)", flags=re.I, max_line=14)
    r.append(_result("certificate_title", "Certificate title", title))
    r.append(_result("issue_date", "Issue date", ctx.scan(
        [r"date\s*of\s*issue", r"issue\s*date", r"issued\s*on", r"awarded\s*on", r"date\s*awarded", r"\bdated?\b"], V_DATE)))
    r.append(_result("expiration_date", "Expiration date", ctx.scan(
        [r"valid\s*(?:until|through|till|thru|to)", r"expir(?:es|ation|y)(?:\s*date)?(?:\s*on)?", r"\bexpires\b"], V_DATE)))
    cn = ctx.scan([r"(?:certificate|credential|serial|license)\s*(?:no\.?|number|id|#)"], V_ID)
    if cn:
        r.append(_result("certificate_number", "Certificate number", cn))
    return r


def extract_form(ctx: Ctx) -> list[FieldResult]:
    r: list[FieldResult] = []
    title = None
    for lay, i, line in _first_lines(ctx, 8):
        if re.search(r"\b(form|application|registration|request|questionnaire|survey|enrol?lment)\b", line.text, re.I):
            cell = max(ctx.cells(lay, i), key=lambda c: sum(len(w.text) for w in c))
            title = Hit(clean_value(ctx.ctext(cell)), cell, lay.page_number, i, "header", 0.9, line.text)
            break
    if title is None:
        title = _tallest_header(ctx, re.compile(r"^$"))
    r.append(_result("form_title", "Form title", title, method=None if title is None else f"header-{title.strategy}"))
    r.append(_result("full_name", "Full name", ctx.scan(
        [r"(?:full|applicant|student|candidate|patient|employee|customer)?\s*\bname\b(?:\s*of\s*(?:the\s*)?\w+)?"], V_NAME)))
    r.append(_result("date_of_birth", "Date of birth", ctx.scan([r"date\s*of\s*birth", r"\bd\.?o\.?b\.?\b", r"birth\s*date", r"\bborn\b"], V_DATE)))
    r.append(_result("national_id", "ID number", ctx.scan(
        [r"national\s*id(?:\s*(?:no\.?|number))?", r"passport\s*(?:no\.?|number|#)", r"identification\s*(?:no\.?|number)",
         r"\bid\s*(?:no\.?|number|#)", r"\bssn\b"], V_ID)))
    r.append(_result("email", "Email", ctx.scan([r"e-?mail(?:\s*address)?"], rf"(?P<v>{EMAIL_RE})")
                     or ctx.phrase(rf"(?P<v>{EMAIL_RE})")))
    r.append(_result("phone", "Phone", ctx.scan([r"(?:phone|mobile|tel(?:ephone)?|contact\s*no\.?)(?:\s*(?:no\.?|number))?"],
                                                rf"(?P<v>{PHONE_RE})")))
    # generic label: value pairs (group "form_field")
    seen = {x.name for x in r}
    pair = re.compile(r"^(?P<l>[A-Za-z][A-Za-z0-9 /().'’#-]{1,40}?)\s*:\s*(?P<v>\S.{0,100})$")
    for lay in ctx.layouts:
        for li, line in enumerate(lay.lines):
            for ci, cell in enumerate(ctx.cells(lay, li)):
                ct = ctx.ctext(cell)
                m = pair.match(ct)
                lab, val, words = (m.group("l"), m.group("v"), cell) if m else (None, None, None)
                if not m and ct.endswith(":") and ci + 1 < len(ctx.cells(lay, li)) and len(ct.split()) <= 5:
                    lab, val, words = ct[:-1], ctx.ctext(ctx.cells(lay, li)[ci + 1]), ctx.cells(lay, li)[ci + 1]
                if lab and val and not lab.lower().startswith(("http", "note")):
                    key = slugify(lab)
                    if key in seen or len(val) > 90:
                        continue
                    seen.add(key)
                    r.append(_result(key, lab.strip().capitalize(), Hit(clean_value(val), words, lay.page_number, li,
                                                                      "same", W_SAME, line.text), group="form_field"))
    return r


def extract_business(ctx: Ctx) -> list[FieldResult]:
    r: list[FieldResult] = []
    for lay, i, line in _first_lines(ctx, 6):
        if line.text.strip():
            cell = max(ctx.cells(lay, i), key=lambda c: sum(len(w.text) for w in c))
            r.append(_result("document_title", "Document title", Hit(clean_value(ctx.ctext(cell)), cell, lay.page_number, i,
                                                                    "header", 0.7, line.text), method="header-first-line"))
            break
    r.append(_result("reference_number", "Reference number", ctx.scan(
        [r"\bref(?:erence)?\.?\s*(?:no\.?|number|#)?", r"our\s*ref(?:erence)?", r"contract\s*(?:no\.?|number|#)"], V_ID)))
    r.append(_result("effective_date", "Effective date", ctx.scan(
        [r"effective\s*date", r"\bdated?\b", r"\bdate\b"], V_DATE)))
    return r


# ----------------------------------------------------------------------------- generic entities
def _entity(name: str, label: str, hits: list[Hit], limit: int = 25) -> FieldResult:
    seen: set[str] = set()
    items: list[dict] = []
    boxes: list[dict] = []
    for h in hits:
        key = h.value.lower()
        if key in seen or not h.value or is_placeholder(h.value):
            continue
        if any(h.value in m.group(0) for m in PLACEHOLDER_RE.finditer(h.support or "")):  # inside "<Company Name>"
            continue
        seen.add(key)
        by_line: dict[int, list[Box]] = {}
        for w in h.words:
            by_line.setdefault(w.line, []).append(w.box)
        bj = boxes_to_json([union(b) for _, b in sorted(by_line.items())], h.page)
        items.append({"value": h.value, "page": h.page, "boxes": bj})
        boxes.extend(bj)
        if len(items) >= limit:
            break
    if not items:
        return FieldResult(name, label, group="entity")
    ocr = [w.conf for h in hits[: len(items)] for w in h.words]
    conf = round(0.80 * max(0.3, min(1.0, (sum(ocr) / max(len(ocr), 1)) / 100.0)), 2)
    return FieldResult(name, label, "; ".join(i["value"] for i in items), conf, items[0]["page"],
                       hits[0].support, "pattern-match", boxes, "entity", items,
                       ocr_quality=round(max(0.0, min(1.0, sum(ocr) / max(len(ocr), 1) / 100.0)), 2), state="extracted")


def extract_entities(ctx: Ctx, layouts: list[PageLayout], category: str) -> list[FieldResult]:
    out = [_entity("dates", "Dates", ctx.all_phrases(DATE_RE, re.I))]
    if category not in ("form",):
        out.append(_entity("amounts", "Amounts", [h for h in ctx.all_phrases(rf"(?:{MONEY_RE})") if re.search(r"[$€£]|[A-Z]{3}|\.\d{2}", h.value)]))
    out.append(_entity("organizations", "Organizations", ctx.all_phrases(ORG_RE)))
    people = ctx.all_phrases(r"(?P<v>(?-i:(?:Mr|Mrs|Ms|Miss|Dr|Prof)\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?))")
    out.append(_entity("people", "People", people))
    out.append(_entity("emails", "Email addresses", ctx.all_phrases(EMAIL_RE)))
    # identifiers: "<label> No./Number/ID: value"
    out.append(_entity("identifiers", "Identifiers", ctx.all_phrases(
        r"(?i:\b(?:no\.?|number|id|ref|reference)\b)\s*[:#]\s*(?P<v>(?=[A-Za-z0-9/_.-]*\d)[A-Za-z0-9][A-Za-z0-9/_.-]{3,28})")))
    return [e for e in out if e.value]


def sections_and_keywords(layouts: list[PageLayout]) -> tuple[list[str], list[str]]:
    lines = [(l, lay) for lay in layouts for l in lay.lines]
    hs = sorted(l.box[3] - l.box[1] for l, _ in lines) or [0.0]
    med = hs[len(hs) // 2]
    heads: list[str] = []
    for i, (l, lay) in enumerate(lines):
        t = re.sub(r"\s+", " ", l.text).strip()
        words = t.split()
        if not 1 <= len(words) <= 8 or t.endswith((".", ",", ";")) or i == 0 or PLACEHOLDER_RE.search(t):
            continue
        # a heading is one run of text: not several table cells, not an address or an amount, and not a small caption above a larger value
        if "  " in l.text.strip() or "," in t or sum(ch.isdigit() for ch in t) >= 3:
            continue
        if i + 1 < len(lines) and (l.box[3] - l.box[1]) <= 0.88 * (lines[i + 1][0].box[3] - lines[i + 1][0].box[1]):
            continue
        numbered = re.match(r"^\d+(?:\.\d+)*[.)]?\s+[A-Z]", t)
        caps = t.isupper() and len(t) > 4
        tall = (l.box[3] - l.box[1]) > 1.25 * med and len(words) <= 6
        if numbered or caps or tall:
            heads.append(t)
    text = strip_placeholders("\n".join(lay.text for lay in layouts))
    return heads[:12], keyword_counts(text, 10)


CATEGORY_EXTRACTORS = {
    "invoice": lambda ctx: extract_invoice(ctx),
    "academic_transcript": lambda ctx: extract_university(ctx, "academic_transcript"),
    "university_document": lambda ctx: extract_university(ctx, "university_document"),
    "certificate": lambda ctx: extract_certificate(ctx),
    "form": lambda ctx: extract_form(ctx),
    "business_document": lambda ctx: extract_business(ctx),
    "other": lambda ctx: [],
}

# Name-like fields that may be recovered by transformer QA when the rules found nothing.
QA_FALLBACK = {
    "seller_name": "Which company issued this invoice?", "buyer_name": "Who is the invoice billed to?",
    "student_name": "What is the name of the student?", "university_name": "Which university is mentioned?",
    "recipient_name": "Who received this certificate?", "issuing_organization": "Which organization issued this certificate?",
    "full_name": "What is the full name of the applicant?",
}
QA_FALLBACK_MIN_SCORE = 0.30


def extract_fields(category: str, layouts: list[PageLayout], *, qa=None) -> list[FieldResult]:  # noqa: ANN001
    ctx = Ctx(layouts)
    fields = CATEGORY_EXTRACTORS.get(category, lambda c: [])(ctx)
    fields = [f for f in fields]
    # transformer-QA fallback for missing name-like core fields (transparent method label, low weight)
    if qa is not None:
        # every page is searched (first 40 lines of each); the best-scoring span over all pages wins
        for f in fields:
            if f.value is None and f.name in QA_FALLBACK:
                best = None
                for lay in layouts:
                    text = "\n".join(l.text for l in lay.lines[:40])
                    if not text.strip():
                        continue
                    try:
                        span = qa.answer(QA_FALLBACK[f.name], text)
                    except Exception as exc:  # model unavailable: leave the field empty rather than guess
                        log.warning("QA fallback unavailable: %s", type(exc).__name__)
                        return fields + extract_entities(ctx, layouts, category)
                    if span and span.score >= QA_FALLBACK_MIN_SCORE and 1 <= len(span.text.split()) <= 8 \
                            and (best is None or span.score > best[0].score):
                        best = (span, lay)
                if best:
                    span, lay = best
                    found = locate_in(lay.words, span.text)
                    q = [w.conf for w in lay.words for b in found
                         if b[0] - 1e-6 <= (w.box[0] + w.box[2]) / 2 <= b[2] + 1e-6 and b[1] - 1e-6 <= (w.box[1] + w.box[3]) / 2 <= b[3] + 1e-6]
                    f.value, f.confidence = clean_value(span.text), round(0.8 * span.score, 2)
                    f.page, f.supporting, f.method = lay.page_number, span.text, "transformer-qa"
                    f.boxes = boxes_to_json(found, lay.page_number)
                    f.ocr_quality = round(max(0.0, min(1.0, sum(q) / len(q) / 100.0)), 2) if q else None  # unknown if span not located
                    f.state = _state(f.value, f.confidence, f.ocr_quality, None)
    fields += extract_entities(ctx, layouts, category)
    return fields
