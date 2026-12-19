"""Extractive question answering with distilbert-base-cased-distilled-squad (lazy, thread-safe).

Span decoding is implemented here (sliding window over long contexts, softmax over context tokens only,
span score = P(start) * P(end)) rather than relying on a pipeline helper. The score is the model's own
probability for the span within its window; it is not a calibrated correctness probability and the SQuAD 1.1
model has no "no answer" output, so callers must apply thresholds (see answering.py)."""
from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass

import numpy as np

from app.core.config import get_settings

log = logging.getLogger(__name__)


def _trim_end(context: str, c0: int, c1: int) -> int:
    """Drop trailing , ; : and a sentence-final period (but keep the period of "Co." or "3.5")."""
    while c1 > c0 and context[c1 - 1] in ",;:":
        c1 -= 1
    if c1 - c0 > 1 and context[c1 - 1] == ".":
        last = re.findall(r"[A-Za-z]+$", context[c0:c1 - 1])
        if context[c1 - 2].isdigit() or (last and len(last[0]) >= 4 and context[c1 - 2].islower()):
            c1 -= 1
    return c1


@dataclass
class Span:
    text: str
    score: float
    start: int  # char offsets in the context
    end: int


class QAModel:
    def __init__(self) -> None:
        self._tok = None
        self._model = None
        self._lock = threading.Lock()
        self.load_seconds: float | None = None
        self.error: str | None = None

    @property
    def name(self) -> str:
        return get_settings().qa_model

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def _load(self) -> None:
        if self._model is None:
            with self._lock:
                if self._model is None:
                    import torch
                    from transformers import AutoModelForQuestionAnswering, AutoTokenizer

                    t = time.time()
                    try:
                        tok = AutoTokenizer.from_pretrained(self.name)
                        model = AutoModelForQuestionAnswering.from_pretrained(self.name)
                    except Exception as exc:
                        self.error = f"{type(exc).__name__}: {exc}"
                        raise
                    model.eval()
                    torch.set_grad_enabled(False)
                    self._tok, self._model = tok, model
                    self.load_seconds = round(time.time() - t, 2)
                    self.error = None

    def answer(self, question: str, context: str, *, max_answer_tokens: int = 30, max_len: int = 384,
               stride: int = 128) -> Span | None:
        """Best span for `question` in `context`, or None if the context is empty."""
        if not context.strip():
            return None
        self._load()
        import torch

        tok, model = self._tok, self._model
        enc = tok(question, context, truncation="only_second", max_length=max_len, stride=stride,
                  return_overflowing_tokens=True, return_offsets_mapping=True, padding=True, return_tensors="pt")
        offsets = enc.pop("offset_mapping")
        enc.pop("overflow_to_sample_mapping", None)
        with self._lock, torch.no_grad():
            out = model(**{k: v for k, v in enc.items() if k in ("input_ids", "attention_mask")})
        best: Span | None = None
        for i in range(enc["input_ids"].shape[0]):
            seq_ids = enc.sequence_ids(i)
            ctx_mask = np.array([sid == 1 for sid in seq_ids])
            if not ctx_mask.any():
                continue
            s_log = out.start_logits[i].numpy().astype(np.float64)
            e_log = out.end_logits[i].numpy().astype(np.float64)
            s_log = np.where(ctx_mask, s_log, -1e30)
            e_log = np.where(ctx_mask, e_log, -1e30)
            sp = np.exp(s_log - s_log.max()); sp /= sp.sum()
            ep = np.exp(e_log - e_log.max()); ep /= ep.sum()
            n = len(sp)
            mat = np.triu(np.outer(sp, ep))  # start <= end
            mat = np.tril(mat, k=max_answer_tokens - 1)  # length limit
            idx = int(mat.argmax())
            a, b = divmod(idx, n)
            score = float(mat[a, b])
            if score <= 0 or not ctx_mask[a] or not ctx_mask[b]:
                continue
            c0, c1 = int(offsets[i][a][0]), int(offsets[i][b][1])
            if c1 <= c0:
                continue
            # snap to whole words: token offsets can cut "5,494.80" after "5,494"
            while c0 > 0 and not context[c0 - 1].isspace():
                c0 -= 1
            while c1 < len(context) and not context[c1].isspace():
                c1 += 1
            c1 = _trim_end(context, c0, c1)
            if c1 <= c0:
                continue
            if best is None or score > best.score:
                best = Span(context[c0:c1].strip(), score, c0, c1)
        return best

    def info(self) -> dict:
        return {"key": "qa", "name": self.name, "task": "Extractive question answering (SQuAD)",
                "loaded": self.loaded, "load_seconds": self.load_seconds, "error": self.error, "device": "cpu"}


_qa = QAModel()


def get_qa() -> QAModel:
    return _qa
