"""Sentence-Transformers embeddings (all-MiniLM-L6-v2 by default), lazily loaded once, thread-safe."""
from __future__ import annotations

import logging
import threading
import time

import numpy as np

from app.core.config import get_settings

log = logging.getLogger(__name__)


class EmbeddingService:
    def __init__(self) -> None:
        self._model = None
        self._lock = threading.Lock()
        self.load_seconds: float | None = None
        self.error: str | None = None

    @property
    def name(self) -> str:
        return get_settings().embedding_model

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def _get(self):  # noqa: ANN202
        if self._model is None:
            with self._lock:
                if self._model is None:
                    from sentence_transformers import SentenceTransformer

                    t = time.time()
                    try:
                        self._model = SentenceTransformer(self.name, device="cpu")
                    except Exception as exc:
                        self.error = f"{type(exc).__name__}: {exc}"
                        raise
                    self.load_seconds = round(time.time() - t, 2)
                    self.error = None
        return self._model

    def encode(self, texts: list[str], batch_size: int = 32) -> np.ndarray:
        """L2-normalised float32 embeddings, shape (n, dim). Inner product == cosine similarity."""
        if not texts:
            return np.zeros((0, 384), dtype=np.float32)
        model = self._get()
        with self._lock:  # torch inference is not guaranteed thread-safe on a shared model
            vecs = model.encode(texts, batch_size=batch_size, convert_to_numpy=True, normalize_embeddings=True,
                                show_progress_bar=False)
        return vecs.astype(np.float32)

    def info(self) -> dict:
        return {"key": "embedding", "name": self.name, "task": "Semantic embeddings (retrieval, classification)",
                "loaded": self.loaded, "load_seconds": self.load_seconds, "error": self.error, "device": "cpu"}


_embedder = EmbeddingService()


def get_embedder() -> EmbeddingService:
    return _embedder
