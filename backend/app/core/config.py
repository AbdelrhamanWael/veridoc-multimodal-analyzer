"""Application configuration (environment variables, prefix IDA_, optional .env at project root)."""
from __future__ import annotations

import os
import shutil
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]  # intelligent-document-analyzer/

_TESS_CANDIDATES = [
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR" / "tesseract.exe",
    Path("C:/Program Files/Tesseract-OCR/tesseract.exe"),
    Path("C:/Program Files (x86)/Tesseract-OCR/tesseract.exe"),
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_DIR / ".env", env_prefix="IDA_", extra="ignore")

    app_name: str = "Veridoc"
    app_version: str = "1.0.0"
    data_dir: Path = ROOT_DIR / "storage"
    database_url: str | None = None
    auto_migrate: bool = True

    # Upload limits / security
    max_upload_mb: int = 25
    max_pdf_pages: int = 60
    max_image_pixels: int = 80_000_000
    cors_origins: list[str] = Field(default_factory=lambda: [
        "http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:4173", "http://127.0.0.1:4173"])

    # Who may embed the app in a frame. Nobody by default; a host that shows the app inside its own page (for example a Hugging Face
    # Space) sets IDA_FRAME_ANCESTORS="https://huggingface.co". Space-separated CSP sources.
    frame_ancestors: str = "'none'"

    # OCR / vision
    tesseract_cmd: str | None = None
    ocr_lang: str = "eng"
    ocr_dpi: int = 200
    native_text_min_chars: int = 40
    ocr_low_confidence: float = 70.0  # mean word confidence (0-100) below which the alternative preprocessing is tried

    # NLP models (downloaded from Hugging Face on first use, then cached)
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    qa_model: str = "distilbert-base-cased-distilled-squad"
    warmup_models: bool = True   # load the NLP models in a background thread at startup (still lazy on import)
    models_offline: bool = False  # set true to forbid network access (HF_HUB_OFFLINE)

    # Retrieval / QA thresholds (chosen from measured dev-set score distributions; see docs/evaluation.md)
    retrieval_top_k: int = 5
    retrieval_min_similarity: float = 0.20
    qa_min_score: float = 0.10
    qa_contexts: int = 3

    worker_threads: int = 1

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{(self.data_dir / 'app.db').as_posix()}"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def vector_dir(self) -> Path:
        return self.data_dir / "vector_store"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def resolve_tesseract(self) -> str | None:
        if self.tesseract_cmd and Path(self.tesseract_cmd).exists():
            return self.tesseract_cmd
        found = shutil.which("tesseract")
        if found:
            return found
        for c in _TESS_CANDIDATES:
            if c.exists():
                return str(c)
        return None

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.uploads_dir, self.processed_dir, self.vector_dir):
            d.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.models_offline:
        os.environ["HF_HUB_OFFLINE"] = "1"
    return s
