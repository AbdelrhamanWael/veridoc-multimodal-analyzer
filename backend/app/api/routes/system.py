from __future__ import annotations

import platform
import shutil
import sys

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.database.database import get_db
from app.models import Document
from app.schemas.api import ModelStatus, SettingsUpdate
from app.services import layoutlmv3_service, settings_service, yolo_service
from app.services.embedding_service import get_embedder
from app.services.ocr_service import get_engine
from app.services.qa_model import get_qa
from app.workers.processor import queue

router = APIRouter(tags=["system"])


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "version": get_settings().app_version}


@router.get("/settings")
def read_settings(db: Session = Depends(get_db)) -> dict:
    return {"values": settings_service.get_runtime(db), "defaults": settings_service.defaults()}


@router.put("/settings")
def write_settings(body: SettingsUpdate, db: Session = Depends(get_db)) -> dict:
    changes = body.model_dump(exclude_none=True)
    return {"values": settings_service.update_runtime(db, changes), "defaults": settings_service.defaults()}


@router.post("/settings/reset")
def reset(db: Session = Depends(get_db)) -> dict:
    return {"values": settings_service.reset_runtime(db), "defaults": settings_service.defaults()}


def _models() -> list[ModelStatus]:
    s = get_settings()
    out = []
    try:
        eng = get_engine()
        out.append(ModelStatus(key="ocr", name=f"Tesseract {eng.info()['version']}", task="Optical character recognition (OpenCV preprocessing + Tesseract)",
                               loaded=True, device="cpu", detail=eng.info()))
    except Exception as exc:  # engine missing: report, do not crash the settings page
        out.append(ModelStatus(key="ocr", name="Tesseract OCR", task="Optical character recognition", loaded=False,
                               error=getattr(exc, "message", str(exc))))
    out.append(ModelStatus(**get_embedder().info()))
    out.append(ModelStatus(**get_qa().info()))
    return out


@router.get("/system/models", response_model=list[ModelStatus])
def models() -> list[ModelStatus]:
    return _models()


@router.post("/system/models/{key}/warmup", response_model=ModelStatus)
def warmup(key: str) -> ModelStatus:
    try:
        if key == "embedding":
            get_embedder().encode(["warm up"])
        elif key == "qa":
            get_qa().answer("What?", "Warm up context.")
        elif key != "ocr":
            raise NotFoundError("Unknown model.")
    except NotFoundError:
        raise
    except Exception:
        pass  # error is recorded on the model object and returned below
    return next(m for m in _models() if m.key == key)


@router.get("/system/info")
def info(db: Session = Depends(get_db)) -> dict:
    s = get_settings()
    usage = shutil.disk_usage(s.data_dir)

    def folder(p) -> int:  # noqa: ANN001
        return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0

    return {
        "app": s.app_name, "version": s.app_version, "python": sys.version.split()[0], "platform": platform.platform(),
        "database": "SQLite (SQLAlchemy 2, Alembic migrations)", "data_dir": str(s.data_dir),
        "storage": {"uploads_bytes": folder(s.uploads_dir), "processed_bytes": folder(s.processed_dir), "vectors_bytes": folder(s.vector_dir),
                    "database_bytes": (s.data_dir / "app.db").stat().st_size if (s.data_dir / "app.db").exists() else 0,
                    "disk_free_bytes": usage.free, "documents": db.scalar(select(func.count(Document.id))) or 0},
        "limits": {"max_upload_mb": s.max_upload_mb, "max_pdf_pages": s.max_pdf_pages, "accepted_types": ["PDF", "PNG", "JPG", "JPEG"]},
        "worker": {"threads": s.worker_threads},
    }


@router.get("/system/layoutlmv3-status")
def layoutlmv3_status() -> dict:
    return layoutlmv3_service.get_status()


@router.get("/system/yolo-status")
def yolo_status() -> dict:
    return yolo_service.get_status()
