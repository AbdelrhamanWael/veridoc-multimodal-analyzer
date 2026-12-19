"""ORM entities: Document, DocumentPage, ExtractedField, DocumentChunk, ChatMessage, AppSetting."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, deferred, mapped_column, relationship

from app.database.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_id() -> str:
    return uuid.uuid4().hex


# Allowed values (plain strings: erasable, SQLite friendly)
STATUSES = ("uploaded", "processing", "completed", "failed")
STAGES = ("queued", "preprocessing", "ocr", "classification", "extraction", "indexing", "done")
CATEGORIES = ("invoice", "form", "university_document", "academic_transcript", "certificate", "business_document", "other")


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    original_filename: Mapped[str] = mapped_column(String(255))
    stored_filename: Mapped[str] = mapped_column(String(80), unique=True)
    storage_path: Mapped[str] = mapped_column(String(300))  # relative to data_dir
    mime_type: Mapped[str] = mapped_column(String(80))
    file_size: Mapped[int] = mapped_column(Integer)
    page_count: Mapped[int] = mapped_column(Integer, default=0)

    document_type: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    classification_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    classification_detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    keywords: Mapped[list | None] = mapped_column(JSON, nullable=True)
    text_source: Mapped[str | None] = mapped_column(String(10), nullable=True)  # native | ocr | mixed
    ocr_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)  # mean word confidence 0-100

    status: Mapped[str] = mapped_column(String(12), default="uploaded", index=True)
    processing_stage: Mapped[str] = mapped_column(String(16), default="queued")
    stage_timings: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # stage -> milliseconds
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)

    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    processing_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    pages: Mapped[list[DocumentPage]] = relationship(
        back_populates="document", cascade="all, delete-orphan", order_by="DocumentPage.page_number")
    fields: Mapped[list[ExtractedField]] = relationship(
        back_populates="document", cascade="all, delete-orphan", order_by="ExtractedField.position")
    chunks: Mapped[list[DocumentChunk]] = relationship(
        back_populates="document", cascade="all, delete-orphan", order_by="DocumentChunk.chunk_index")
    messages: Mapped[list[ChatMessage]] = relationship(
        back_populates="document", cascade="all, delete-orphan", order_by="ChatMessage.id")


class DocumentPage(Base):
    __tablename__ = "document_pages"
    __table_args__ = (UniqueConstraint("document_id", "page_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page_number: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, default="")
    width: Mapped[int] = mapped_column(Integer, default=0)   # pixel size of the original-frame render used for coordinates
    height: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(10), default="ocr")  # native | ocr
    ocr_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    word_count: Mapped[int] = mapped_column(Integer, default=0)
    page_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # preprocessing steps/metrics, psm, variant, rotation
    # Lines + words with normalised boxes (original frame). Deferred: large.
    layout: Mapped[dict | None] = deferred(mapped_column(JSON, nullable=True))

    document: Mapped[Document] = relationship(back_populates="pages")


class ExtractedField(Base):
    __tablename__ = "extracted_fields"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))           # machine key, e.g. invoice_number
    label: Mapped[str] = mapped_column(String(80))          # display label
    group: Mapped[str] = mapped_column(String(20), default="core")  # core | entity | table
    value: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    items: Mapped[list | None] = mapped_column(JSON, nullable=True)  # structured rows (courses table) / entity lists
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)  # HEURISTIC (strategy weight x OCR quality), not a probability
    ocr_quality: Mapped[float | None] = mapped_column(Float, nullable=True)  # mean OCR word confidence 0..1 of the supporting words (1.0 native)
    # extracted | low_quality | ambiguous | missing | corrected  (derived by the extractor; `corrected` set when a user edits)
    state: Mapped[str] = mapped_column(String(16), default="extracted", server_default="extracted")
    alternatives: Mapped[list | None] = mapped_column(JSON, nullable=True)  # other candidate values when state == ambiguous
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    supporting_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(40), default="rule")
    boxes: Mapped[list | None] = mapped_column(JSON, nullable=True)  # [{page,x0,y0,x1,y1}] normalised
    is_edited: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    document: Mapped[Document] = relationship(back_populates="fields")


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page_number: Mapped[int] = mapped_column(Integer)
    chunk_index: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    line_start: Mapped[int] = mapped_column(Integer, default=0)
    line_end: Mapped[int] = mapped_column(Integer, default=0)
    embedding_ref: Mapped[int | None] = mapped_column(Integer, nullable=True)  # row in the document's FAISS index
    boxes: Mapped[list | None] = mapped_column(JSON, nullable=True)  # line boxes of this chunk

    document: Mapped[Document] = relationship(back_populates="chunks")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(10))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    sources: Mapped[list | None] = mapped_column(JSON, nullable=True)  # citations
    meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)     # method, scores, abstained, timings

    document: Mapped[Document] = relationship(back_populates="messages")


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON, nullable=True)
