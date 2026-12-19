"""FastAPI application factory."""
from __future__ import annotations

import logging
import mimetypes
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import chat, documents, fields, stats, system
from app.core.config import ROOT_DIR, get_settings
from app.core.exceptions import AppError
from app.database.database import init_db
from app.workers.processor import queue

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")

# Windows registries often map .mjs to text/plain, which browsers refuse for module scripts (the PDF.js worker is an .mjs file).
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("text/javascript", ".js")

# The SPA needs: its own scripts and the PDF.js worker (same origin or blob), inline styles (Motion, Recharts), page images (data/blob).
CSP = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "font-src 'self' data:; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; "
       "form-action 'self'")


def _warmup() -> None:
    try:
        from app.services.embedding_service import get_embedder
        from app.services.qa_model import get_qa

        get_embedder().encode(["warm up"])
        get_qa().answer("What?", "Warm up context.")
        log.info("NLP models ready")
    except Exception as exc:  # models stay lazy; the error is shown on the Settings page
        log.warning("model warm-up failed: %s", type(exc).__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):  # noqa: ANN201
    s = get_settings()
    s.ensure_dirs()
    init_db()
    from app.database.database import SessionLocal
    from app.services.document_service import sweep_orphans

    with SessionLocal() as db:
        swept = sweep_orphans(db)
    if swept:
        log.info("removed %d orphaned file(s)", swept)
    queue.start(s.worker_threads)
    if s.warmup_models:
        threading.Thread(target=_warmup, daemon=True, name="model-warmup").start()
    n = queue.recover()
    if n:
        log.info("re-queued %d interrupted document(s)", n)
    yield
    queue.stop()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title=f"{s.app_name} - Intelligent Document Analyzer API", version=s.app_version, lifespan=lifespan,
                  description="OCR, document understanding, semantic search and evidence-grounded question answering.")
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # noqa: ANN001, ANN202
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json")):  # Swagger UI loads assets from a CDN
            resp.headers.setdefault("Content-Security-Policy", f"{CSP}; frame-ancestors {s.frame_ancestors}")
        if s.frame_ancestors.strip() == "'none'":  # X-Frame-Options cannot express an allow-list, so it is only sent when nobody may frame
            resp.headers.setdefault("X-Frame-Options", "DENY")
        return resp

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):  # noqa: ANN202
        return JSONResponse(status_code=exc.status_code, content={"error": {"code": exc.code, "message": exc.message}})

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):  # noqa: ANN202
        msg = "; ".join(f"{'.'.join(str(p) for p in e['loc'][1:])}: {e['msg']}" for e in exc.errors()[:4])
        return JSONResponse(status_code=422, content={"error": {"code": "validation_failed", "message": msg or "Invalid request."}})

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception):  # noqa: ANN202
        log.exception("unhandled error (%s)", type(exc).__name__)
        return JSONResponse(status_code=500, content={"error": {"code": "internal_error", "message": "Something went wrong on the server."}})

    for r in (documents.router, fields.router, chat.router, stats.router, system.router):
        app.include_router(r, prefix="/api")

    dist = ROOT_DIR / "frontend" / "dist"
    if dist.exists():  # single-process demo: serve the built SPA
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):  # noqa: ANN202
            if path == "api" or path.startswith("api/"):  # an unknown API path must be a JSON 404, never the HTML shell
                return JSONResponse(status_code=404, content={"error": {"code": "not_found", "message": "Unknown API endpoint."}})
            f = (dist / path).resolve()
            if path and str(f).startswith(str(dist.resolve())) and f.is_file():
                return FileResponse(f)
            return FileResponse(dist / "index.html")
    return app


app = create_app()
