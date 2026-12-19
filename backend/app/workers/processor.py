"""Lightweight local background worker (thread pool). Processing state lives in the database, not in memory."""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor

from app.database.database import SessionLocal
from app.models import Document
from app.services.pipeline import process_document

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 3


class ProcessingQueue:
    def __init__(self) -> None:
        self._pool: ThreadPoolExecutor | None = None
        self._active: set[str] = set()
        self._lock = threading.Lock()

    def start(self, workers: int = 1) -> None:
        if self._pool is None:
            self._pool = ThreadPoolExecutor(max_workers=max(1, workers), thread_name_prefix="doc-worker")

    def stop(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None

    def submit(self, doc_id: str) -> bool:
        """Queue a document. Returns False (no duplicate work) if it is already queued or running."""
        if self._pool is None:
            self.start()
        with self._lock:
            if doc_id in self._active:
                return False
            self._active.add(doc_id)
        fut: Future = self._pool.submit(process_document, doc_id)  # type: ignore[union-attr]
        fut.add_done_callback(lambda _f, d=doc_id: self._release(d))
        return True

    def _release(self, doc_id: str) -> None:
        with self._lock:
            self._active.discard(doc_id)

    def wait_idle(self, timeout: float = 60.0) -> bool:
        """Block until nothing is queued or running (used by tests so no worker outlives the process's log streams)."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            with self._lock:
                if not self._active:
                    return True
            time.sleep(0.1)
        return False

    def is_active(self, doc_id: str) -> bool:
        with self._lock:
            return doc_id in self._active

    def recover(self) -> int:
        """On startup: re-queue documents interrupted by a restart (bounded attempts)."""
        n = 0
        with SessionLocal() as db:
            for d in db.query(Document).filter(Document.status.in_(("uploaded", "processing"))).all():
                if (d.attempts or 0) >= MAX_ATTEMPTS:
                    d.status, d.error_message = "failed", "Processing was interrupted repeatedly. Try reprocessing the document."
                    continue
                d.status, d.processing_stage = "uploaded", "queued"
                if self.submit(d.id):
                    n += 1
            db.commit()
        return n


queue = ProcessingQueue()
