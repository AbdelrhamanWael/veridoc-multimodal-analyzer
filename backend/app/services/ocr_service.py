"""OCR behind a small interface so other engines (PaddleOCR, EasyOCR) can be added later."""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np

from app.core.config import get_settings
from app.core.exceptions import AppError

log = logging.getLogger(__name__)


@dataclass
class RawWord:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    conf: float      # 0-100
    group: tuple     # (block, paragraph, line) reading-order key from the engine


@dataclass
class OCRResult:
    words: list[RawWord]
    engine: str
    psm: int

    @property
    def mean_conf(self) -> float:
        return sum(w.conf for w in self.words) / len(self.words) if self.words else 0.0

    @property
    def quality(self) -> float:
        """Total confidently-recognised words: favours the variant that reads more text correctly."""
        return sum(w.conf for w in self.words if w.conf >= 50) / 100.0


class OCREngine(ABC):
    name = "abstract"

    @abstractmethod
    def recognize(self, image: np.ndarray, *, psm: int = 3) -> OCRResult: ...

    @abstractmethod
    def info(self) -> dict: ...


class TesseractEngine(OCREngine):
    name = "tesseract"

    def __init__(self) -> None:
        import pytesseract

        s = get_settings()
        cmd = s.resolve_tesseract()
        if not cmd:
            raise AppError("Tesseract OCR is not installed or not found. Set IDA_TESSERACT_CMD (see README).",
                           code="ocr_unavailable", status_code=503)
        pytesseract.pytesseract.tesseract_cmd = cmd
        self._pt = pytesseract
        self._lang = s.ocr_lang

    def recognize(self, image: np.ndarray, *, psm: int = 3) -> OCRResult:
        pt = self._pt
        cfg = f"--oem 1 --psm {psm} -c preserve_interword_spaces=1"
        data = pt.image_to_data(image, lang=self._lang, config=cfg, output_type=pt.Output.DICT)
        words: list[RawWord] = []
        for i, txt in enumerate(data["text"]):
            txt = (txt or "").strip()
            conf = float(data["conf"][i])
            if not txt or conf < 0:
                continue
            x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
            words.append(RawWord(txt, x, y, x + w, y + h, conf,
                                 (data["block_num"][i], data["par_num"][i], data["line_num"][i])))
        return OCRResult(words, self.name, psm)

    def info(self) -> dict:
        try:
            ver = str(self._pt.get_tesseract_version())
        except Exception:
            ver = "unknown"
        return {"engine": self.name, "version": ver, "language": self._lang}


_engine: OCREngine | None = None


def get_engine() -> OCREngine:
    global _engine
    if _engine is None:
        _engine = TesseractEngine()
    return _engine
