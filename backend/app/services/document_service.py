"""Upload validation, storage, deletion and file-path safety."""
from __future__ import annotations

import io
import logging
import re
import shutil
import unicodedata
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import FileTooLarge, NotFoundError, UnsupportedFile, ValidationFailed
from app.models import Document, new_id
from app.services import pdf_service, retrieval_service

log = logging.getLogger(__name__)

ALLOWED = {
    "pdf": ({"application/pdf"}, b"%PDF-"),
    "png": ({"image/png"}, b"\x89PNG\r\n\x1a\n"),
    "jpg": ({"image/jpeg", "image/jpg", "image/pjpeg"}, b"\xff\xd8\xff"),
    "jpeg": ({"image/jpeg", "image/jpg", "image/pjpeg"}, b"\xff\xd8\xff"),
}
CANON_MIME = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg"}


def safe_display_name(name: str) -> str:
    name = Path((name or "").replace("\\", "/")).name
    name = "".join(c for c in unicodedata.normalize("NFKC", name) if c.isprintable() and c not in '<>:"|?*')
    name = name.strip(" .")[:200]
    return name or "document"


def validate_and_store(db: Session, filename: str, content_type: str | None, stream) -> Document:  # noqa: ANN001
    s = get_settings()
    display = safe_display_name(filename)
    ext = display.rsplit(".", 1)[-1].lower() if "." in display else ""
    if ext not in ALLOWED:
        raise UnsupportedFile("Unsupported file type. Upload a PDF, PNG, JPG or JPEG file.")
    mimes, magic = ALLOWED[ext]
    ctype = (content_type or "").split(";")[0].strip().lower()
    if ctype not in mimes:
        raise UnsupportedFile(f"The declared content type '{ctype or 'unknown'}' does not match a .{ext} file.", code="mime_mismatch")

    s.uploads_dir.mkdir(parents=True, exist_ok=True)
    doc_id = new_id()
    stored = f"{doc_id}.{ 'jpg' if ext == 'jpeg' else ext}"
    dest = s.uploads_dir / stored
    size = 0
    try:
        with open(dest, "wb") as out:
            first = True
            while chunk := stream.read(1024 * 1024):
                if first:
                    if not chunk.startswith(magic):
                        raise UnsupportedFile(f"The file content is not a valid .{ext} file.", code="content_mismatch")
                    first = False
                size += len(chunk)
                if size > s.max_upload_bytes:
                    raise FileTooLarge(f"The file exceeds the {s.max_upload_mb} MB limit.")
                out.write(chunk)
        if size == 0:
            raise ValidationFailed("The file is empty.", code="empty_file")
        pages = _inspect(dest, ext)
    except Exception:
        _safe_unlink(dest)
        raise
    doc = Document(id=doc_id, original_filename=display, stored_filename=stored, storage_path=f"uploads/{stored}",
                   mime_type=CANON_MIME[ext], file_size=size, page_count=pages, status="uploaded", processing_stage="queued")
    db.add(doc)
    db.commit()
    return doc


def _safe_unlink(path: Path) -> None:
    import gc
    import time

    for _ in range(5):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError:  # Windows: a handle may still be draining
            gc.collect()
            time.sleep(0.1)
    log.warning("could not remove a rejected upload")


def _inspect(path: Path, ext: str) -> int:
    """Cheap structural validation so corrupted files are rejected at upload with a clear message."""
    s = get_settings()
    if ext == "pdf":
        n = pdf_service.page_count(path)
        if n > s.max_pdf_pages:
            raise ValidationFailed(f"The PDF has {n} pages; the limit is {s.max_pdf_pages}.", code="too_many_pages")
        return n
    Image.MAX_IMAGE_PIXELS = s.max_image_pixels
    try:
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            w, h = im.size
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise UnsupportedFile("The image is corrupted or cannot be read.", code="corrupted_file") from exc
    if w * h > s.max_image_pixels:
        raise ValidationFailed("The image resolution is too large.", code="image_too_large")
    return 1


def file_path(doc: Document) -> Path:
    """Resolve the stored path and make sure it is inside the data directory (path-traversal protection)."""
    s = get_settings()
    p = (s.data_dir / doc.storage_path).resolve()
    if not str(p).startswith(str(s.data_dir.resolve())):
        raise NotFoundError("File not available.")
    if not p.exists():
        raise NotFoundError("The stored file is missing.")
    return p


def processed_dir(doc_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", doc_id):
        raise NotFoundError("Document not found.")
    return get_settings().processed_dir / doc_id


def remove_artifacts(doc_id: str, *, keep_upload: bool = True) -> None:
    """Best-effort removal of everything derived from (and, optionally, including) the stored file. Never raises."""
    shutil.rmtree(processed_dir(doc_id), ignore_errors=True)
    retrieval_service.delete_index(doc_id)
    if not keep_upload:
        for p in get_settings().uploads_dir.glob(f"{doc_id}.*"):
            _safe_unlink(p)


def sweep_orphans(db: Session) -> int:
    """Remove stored files / processed folders / vector indexes that belong to no document (e.g. after a crash)."""
    s = get_settings()
    known = {i for (i,) in db.query(Document.id).all()}
    removed = 0
    for p in list(s.uploads_dir.glob("*.*")) + list(s.vector_dir.glob("*.faiss")):
        if p.stem not in known:
            _safe_unlink(p)
            removed += 1
    for p in s.processed_dir.iterdir() if s.processed_dir.exists() else []:
        if p.is_dir() and p.name not in known:
            shutil.rmtree(p, ignore_errors=True)
            removed += 1
    return removed


def delete_document(db: Session, doc: Document) -> None:
    doc_id = doc.id
    db.delete(doc)  # cascades: pages, fields, chunks, chat messages
    db.commit()
    remove_artifacts(doc_id, keep_upload=False)


def load_image_bgr(path: Path):  # noqa: ANN201
    """Original frame for images: EXIF-orientation applied (what browsers show), BGR uint8."""
    import numpy as np
    from PIL import ImageOps

    s = get_settings()
    Image.MAX_IMAGE_PIXELS = s.max_image_pixels
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", im.size, (255, 255, 255))
            rgba = im.convert("RGBA")
            bg.paste(rgba, mask=rgba.split()[3])
            im = bg
        rgb = np.asarray(im.convert("RGB"))
    return rgb[:, :, ::-1].copy()
