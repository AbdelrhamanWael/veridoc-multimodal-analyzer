"""Per-document FAISS indexes (cosine similarity via normalised inner product) with a light lexical boost.

One index file per document (storage/vector_store/<doc_id>.faiss) so deleting a document removes its vectors
completely, and multi-document search is simply a merge over several indexes."""
from __future__ import annotations

import logging
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path

import faiss
import numpy as np

from app.core.config import get_settings
from app.utils.text import STOPWORDS

log = logging.getLogger(__name__)
_cache: dict[str, tuple[float, faiss.Index]] = {}
_lock = threading.Lock()


def _path(doc_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", doc_id):
        raise ValueError("invalid document id")
    return get_settings().vector_dir / f"{doc_id}.faiss"


def build_index(doc_id: str, vectors: np.ndarray) -> None:
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)
    data = faiss.serialize_index(index)
    p = _path(doc_id)
    tmp = p.with_suffix(".tmp")
    tmp.write_bytes(data.tobytes())
    os.replace(tmp, p)
    with _lock:
        _cache.pop(doc_id, None)


def _load(doc_id: str) -> faiss.Index | None:
    p = _path(doc_id)
    if not p.exists():
        return None
    mtime = p.stat().st_mtime
    with _lock:
        hit = _cache.get(doc_id)
        if hit and hit[0] == mtime:
            return hit[1]
        idx = faiss.deserialize_index(np.frombuffer(p.read_bytes(), dtype=np.uint8))
        _cache[doc_id] = (mtime, idx)
        return idx


def delete_index(doc_id: str) -> None:
    with _lock:
        _cache.pop(doc_id, None)
    try:
        _path(doc_id).unlink(missing_ok=True)
    except OSError:
        log.warning("could not remove vector index for a deleted document")


def index_exists(doc_id: str) -> bool:
    return _path(doc_id).exists()


@dataclass
class Hit:
    document_id: str
    row: int
    dense: float
    score: float


def content_words(q: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", q.lower()) if w not in STOPWORDS}


def search(doc_ids: list[str], query_vec: np.ndarray, k: int, *, question: str = "",
           texts: dict[tuple[str, int], str] | None = None) -> list[Hit]:
    """Top-k chunks across documents. `score` = dense cosine + 0.08 * (question content words found in the chunk)."""
    qw = content_words(question)
    hits: list[Hit] = []
    for d in doc_ids:
        idx = _load(d)
        if idx is None or idx.ntotal == 0:
            continue
        sims, rows = idx.search(query_vec.reshape(1, -1), min(k, idx.ntotal))
        for sim, row in zip(sims[0], rows[0]):
            if row < 0:
                continue
            boost = 0.0
            if qw and texts is not None and (d, int(row)) in texts:
                tw = content_words(texts[(d, int(row))])
                boost = 0.08 * len(qw & tw) / len(qw)
            hits.append(Hit(d, int(row), float(sim), float(sim) + boost))
    hits.sort(key=lambda h: -h.score)
    return hits[:k]
