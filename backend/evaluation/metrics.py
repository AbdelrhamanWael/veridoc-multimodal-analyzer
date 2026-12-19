"""Evaluation metrics: CER/WER (edit distance), precision/recall/F1, accuracy."""
from __future__ import annotations

import re


def _lev(a: list, b: list) -> int:
    if not a:
        return len(b)
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def cer(ref: str, hyp: str) -> float:
    ref, hyp = norm_text(ref), norm_text(hyp)
    return _lev(list(ref), list(hyp)) / max(len(ref), 1)


def wer(ref: str, hyp: str) -> float:
    r, h = norm_text(ref).split(), norm_text(hyp).split()
    return _lev(r, h) / max(len(r), 1)


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def canon(v) -> str:  # noqa: ANN001
    """Comparison form for field values: case/space/punctuation-insensitive, currency symbols and thousands separators dropped."""
    s = "" if v is None else str(v).lower()
    s = re.sub(r"usd|eur|gbp|[$€£]", "", s)
    return re.sub(r"[^a-z0-9.]", "", s).strip(".")
