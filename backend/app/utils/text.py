"""Shared regular expressions and text helpers (dates, money, identifiers, tokens)."""
from __future__ import annotations

import re
from collections import Counter

MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|"
         r"Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)")
DATE_RE = (rf"(?:\d{{4}}[-/.]\d{{1,2}}[-/.]\d{{1,2}}|\d{{1,2}}[-/.]\d{{1,2}}[-/.]\d{{2,4}}|"
           rf"{MONTH}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}|\d{{1,2}}(?:st|nd|rd|th)?\s+{MONTH}\.?,?\s+\d{{4}})")
CUR = r"(?:USD|EUR|GBP|EGP|SAR|AED|CAD|AUD|CHF|JPY)"
MONEY_RE = rf"(?:{CUR}\s?|[$€£]\s?)?\d[\d,]*(?:\.\d{{1,2}})?(?:\s?{CUR})?"
EMAIL_RE = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
PHONE_RE = r"(?<!\d)\+?\d[\d\s().-]{7,18}\d(?!\d)"
ORG_SUFFIX = (r"(?:Inc\.?|LLC|Ltd\.?|Co\.|Corp\.?|Corporation|Company|Group|GmbH|University|Institute|College|Academy|"
              r"Foundation|Association|Bank|Hospital|Ministry|Agency|Studio|Services|Solutions|Systems|Trading|Supplies|"
              r"Logistics|Clinic|Pharmacy|Centre|Center|Foods|Works|Travel|Bakery|Construction)")
ORG_RE = rf"(?-i:(?:(?:[A-Z][\w&'.-]*|&)\s+){{0,5}})(?i:{ORG_SUFFIX})(?:\s+(?i:of)\s+(?-i:[A-Z][\w&-]*))?"

STOPWORDS = set("""a about above after again all also am an and any are as at be because been before being below between both but by
can could did do does doing down during each few for from further had has have having he her here hers him his how i if in into is it
its just me more most my no nor not now of off on once only or other our out over own same she should so some such than that the their
them then there these they this those through to too under until up very was we were what when where which while who whom why will with
would you your page date total amount please shall may must per""".split())


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:50] or "field"


_ABBREV = {"inc", "co", "ltd", "corp", "llc", "jr", "sr", "dr", "no", "st", "mr", "mrs", "ms", "prof"}


# Fillable-template scaffolding is not document content: "<Company Name>", ">Email Address>", "[Your Name]", "{{date}}" and
# format hints such as "mm/dd/yyyy". It must never be reported as a field value, entity or topic.
PLACEHOLDER_RE = re.compile(
    r"[<>]\s*[A-Za-z][A-Za-z0-9 ./&'-]{1,40}\s*[<>]"
    r"|\[\s*[A-Za-z][A-Za-z0-9 ./&'-]{1,40}\s*\]"
    r"|\{\{?[^{}]{1,40}\}?\}"
    r"|\b(?:mm|dd|yyyy|yy)\s*[/.-]\s*(?:mm|dd|yyyy|yy)(?:\s*[/.-]\s*(?:mm|dd|yyyy|yy))?\b", re.I)


def is_placeholder(v: str | None) -> bool:
    """True when the value is only template scaffolding (nothing left once placeholder spans are removed)."""
    if not v:
        return False
    rest = PLACEHOLDER_RE.sub(" ", v)
    return bool(PLACEHOLDER_RE.search(v)) and len(re.findall(r"[A-Za-z0-9]", rest)) < 3


def strip_placeholders(text: str) -> str:
    return PLACEHOLDER_RE.sub(" ", text)


def clean_value(v: str) -> str:
    out = re.sub(r"\s+", " ", v).strip(" \t:;,-–—|_")
    if out.endswith("."):
        last = out.rstrip(".").split(" ")[-1].lower()
        out = out if last in _ABBREV else out.rstrip(".")
    return out.strip()


def normalize_money(v: str | None) -> str | None:
    """'EUR 1,035.25' / '$1035.25' -> '1035.25' (for comparisons)."""
    if not v:
        return None
    m = re.search(r"\d[\d,]*(?:\.\d+)?", v)
    return m.group(0).replace(",", "") if m else None


def detect_currency(text: str) -> tuple[str | None, bool]:
    """Return (ISO code, explicit?) from a money string."""
    m = re.search(CUR, text)
    if m:
        return m.group(0), True
    for sym, code in (("€", "EUR"), ("£", "GBP"), ("$", "USD")):
        if sym in text:
            return code, False
    return None, False


def keyword_counts(text: str, top: int = 12) -> list[str]:
    toks = [t for t in re.findall(r"[A-Za-z][A-Za-z-]{3,}", text.lower()) if t not in STOPWORDS]
    uni = Counter(toks)
    # a two-word term must be two words that sit next to each other on the page: "photo copier, 70 gram" must not yield "copier gram"
    bi: Counter = Counter()
    for seg in re.split(r"[^a-z -]+| {2,}", text.lower()):  # a double space is a gap between table cells
        st = [t for t in re.findall(r"[a-z][a-z-]{3,}", seg) if t not in STOPWORDS]
        bi.update(f"{a} {b}" for a, b in zip(st, st[1:]))
    scored: dict[str, float] = {w: c for w, c in uni.items() if c >= 1}
    scored.update({b: c * 1.5 for b, c in bi.items() if c >= 2})
    out: list[str] = []
    for w, _ in sorted(scored.items(), key=lambda kv: (-kv[1], kv[0])):
        if any(w in o or o in w for o in out):
            continue
        out.append(w)
        if len(out) >= top:
            break
    return out


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])|\n+", text)
    return [re.sub(r"\s+", " ", p).strip() for p in parts if len(p.split()) >= 4]
