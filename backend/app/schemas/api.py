"""Pydantic request/response models (the API contract; mirrored by frontend/src/types/api.ts)."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Status = Literal["uploaded", "processing", "completed", "failed"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class DocumentOut(ORM):
    id: str
    original_filename: str
    mime_type: str
    file_size: int
    page_count: int
    document_type: str | None
    classification_confidence: float | None
    status: Status
    processing_stage: str
    error_message: str | None
    summary: str | None
    keywords: list[str] | None
    text_source: str | None
    ocr_confidence: float | None
    uploaded_at: datetime
    processed_at: datetime | None
    processing_ms: int | None
    attempts: int
    thumbnail_url: str | None = None
    field_count: int = 0


class PageSummary(ORM):
    page_number: int
    width: int
    height: int
    source: str
    ocr_confidence: float | None
    word_count: int
    page_metadata: dict | None
    has_processed_image: bool = False


class DocumentDetail(DocumentOut):
    classification_detail: dict | None
    stage_timings: dict | None
    pages: list[PageSummary]


class DocumentList(BaseModel):
    items: list[DocumentOut]
    total: int
    page: int
    page_size: int


class StageInfo(BaseModel):
    key: str
    label: str
    state: Literal["pending", "active", "done", "skipped", "failed"]
    duration_ms: int | None = None
    note: str | None = None


class StatusOut(BaseModel):
    id: str
    status: Status
    stage: str
    queued: bool
    progress: float
    stages: list[StageInfo]
    error_message: str | None
    attempts: int


class Word(BaseModel):
    text: str
    box: list[float]
    conf: float


class LineOut(BaseModel):
    index: int
    text: str
    box: list[float]
    conf: float
    words: list[Word] | None = None


class PageDetail(PageSummary):
    text: str
    lines: list[LineOut]


class FieldOut(ORM):
    id: int
    name: str
    label: str
    group: str
    value: str | None
    original_value: str | None
    items: list | None
    confidence: float | None
    confidence_level: Literal["high", "medium", "low", "none"] = "none"
    confidence_kind: Literal["heuristic"] = "heuristic"  # strategy weight x OCR quality; NOT a calibrated probability
    ocr_quality: float | None = None                     # mean OCR word confidence 0..1 of the supporting words
    state: Literal["extracted", "low_quality", "ambiguous", "missing", "corrected"] = "extracted"
    alternatives: list | None = None                     # other candidate values (state == ambiguous)
    source_page: int | None
    supporting_text: str | None
    extraction_method: str
    boxes: list[dict] | None
    is_edited: bool
    updated_at: datetime


class FieldUpdate(BaseModel):
    value: str | None = Field(default=None, max_length=2000)


class BulkDelete(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=200)


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


class ChatMessageOut(ORM):
    id: int
    document_id: str
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    sources: list[dict] | None
    meta: dict | None


class AskResponse(BaseModel):
    user_message: ChatMessageOut
    assistant_message: ChatMessageOut


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = None
    default_view: str | None = None
    preprocessing: str | None = None
    ocr_psm: int | None = None
    qa_field_fallback: bool | None = None
    show_ocr_boxes: bool | None = None
    retrieval_min_similarity: float | None = None
    qa_min_score: float | None = None


class ModelStatus(BaseModel):
    key: str
    name: str
    task: str
    loaded: bool
    load_seconds: float | None = None
    error: str | None = None
    device: str | None = None
    detail: dict[str, Any] | None = None
