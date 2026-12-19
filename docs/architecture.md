# System architecture

## Overview

```
                         +--------------------------------------------------+
Browser (React SPA)      |  FastAPI application (single process)            |
  Overview / Documents   |                                                  |
  Workspace (viewer,     |  api/routes  documents, fields, chat, stats,     |
   fields, text, chat)   |              system        (thin, validation)    |
  Assistant / Analytics  |  services    document, pdf, image_processing,    |
  Settings               |              ocr, classification, extraction,    |
        |   /api  JSON   |              chunking, embedding, retrieval,     |
        +--------------->|              answering, stats, settings          |
                         |  workers     ProcessingQueue (ThreadPoolExecutor)|
                         +----------+-----------------------+---------------+
                                    |                       |
                          SQLite (WAL, Alembic)     files on disk
                          documents, pages,         storage/uploads/<id>.<ext>
                          fields, chunks,           storage/processed/<id>/page_N.png
                          chat, settings            storage/vector_store/<id>.faiss
```

## Request flow (the definition-of-done scenario)

1. `POST /api/documents` validates the file (extension, declared MIME type, magic bytes, size, readable and not encrypted), stores it under a random UUID name, inserts a `Document` row (`uploaded`) and queues it. The response returns immediately.
2. The worker thread runs `services/pipeline.py::process_document`, which persists the current stage on the row so the UI can poll `GET /documents/{id}/status`:
   - **preprocessing**: PDFs are opened with PyMuPDF; pages with a good native text layer are read directly, the others are rendered at 200 dpi. Images are analysed (noise, unevenness, contrast, skew, perspective, orientation) and corrected only where justified. A gray and a binary variant are kept.
   - **ocr**: Tesseract reads the better variant (OCR-in-the-loop choice). Words and lines get normalised boxes, mapped back to the original page frame through one composed homography.
   - **classification**: weighted rules plus zero-shot embedding similarity to type prototypes.
   - **extraction**: type-specific label/value association over the reconstructed layout, generic entities, sections, a grounded summary.
   - **indexing**: line-aware chunks with page and line ranges, MiniLM embeddings, one FAISS index per document.
3. The UI polls the status, then loads the document, the fields and the page images.
4. `POST /documents/{id}/ask` routes the question (summary, list, field, or retrieval + QA), stores both messages with their evidence, and returns them.
5. `PATCH /documents/{id}/fields/{fid}` stores a correction (the extracted value is kept in `original_value`); the assistant reads the corrected value.
6. `DELETE /documents/{id}` removes rows (cascade), the upload, the processed images and the FAISS index; a worker that is mid-processing notices the missing row and cleans up after itself.

## Design decisions

| Decision | Reason |
|---|---|
| One SQLite database in WAL mode, `busy_timeout`, one worker thread | Local, single user, CPU-bound work; avoids lock contention and keeps memory use predictable. |
| Page images live on disk between the preprocessing and OCR stages | Keeps the worker's peak memory low for multi-page PDFs and makes stages restartable. |
| All coordinates normalised to 0..1 in the **original** page frame | The viewer overlays boxes on the unprocessed document; one convention for words, lines, fields and evidence. |
| OCR behind an `OCREngine` interface | The engine is replaceable (a second engine can be added without touching the pipeline). Only Tesseract is implemented. |
| Rules + embeddings for classification, not a trained classifier | No labelled real-world data was available; a trained model on synthetic data would only learn the generator. The limits are documented. |
| Per-document FAISS index | Documents are the unit of deletion and of question scope; deleting a document deletes its index file. |
| Routing before retrieval (field, list, summary) | The SQuAD-style model is poor on tabular text and cannot say "no answer"; known fields are answered from their extracted, user-correctable value. |
| Heuristic confidences are labelled as such | Extraction confidence is strategy weight times OCR quality; the classification score is a softmax match score; the QA number is the span probability ("model score"). None is a calibrated probability and the UI says so. |
| Startup warm-up thread | The two models load in the background so the first user action is not slow; they stay lazy for tests. |
| Orphan sweep at startup | Files, processed folders or indexes without a database row (for example after a crash) are removed. |

## Backend modules

| Module | Responsibility |
|---|---|
| `core/config.py`, `core/exceptions.py` | Settings (env prefix `IDA_`), typed application errors with HTTP codes |
| `database/` | Engine, session helpers, Alembic environment and migration `0001` |
| `models/entities.py`, `schemas/api.py` | ORM entities, Pydantic API contract |
| `services/document_service.py` | Validation, safe storage, path containment, deletion |
| `services/pdf_service.py` | Open (rejects encrypted/corrupt), native text with boxes, rendering |
| `services/image_processing.py` | Analysis and correction (skew, perspective, rotation, noise, illumination, contrast), single homography |
| `services/ocr_service.py`, `ocr_pipeline.py` | Engine interface and Tesseract implementation; variant selection, retries, back-mapping |
| `services/layout.py` | Word/line/page model, geometric row rebuilding, cell splitting, text-to-box location |
| `services/classification_service.py` | Rule and embedding classification with abstention |
| `services/extraction_service.py`, `summarizer.py` | Field extraction per type, entities, grounded summary |
| `services/chunking.py`, `embedding_service.py`, `retrieval_service.py` | Chunks with provenance, embeddings, FAISS |
| `services/qa_model.py`, `answering.py` | Sliding-window extractive QA, routing, abstention, evidence |
| `services/stats_service.py`, `settings_service.py` | Dashboard and analytics aggregates, runtime settings |
| `workers/processor.py` | Queue, duplicate-submit guard, restart recovery (at most 3 attempts) |

## Frontend modules

`pages/` (Overview, Documents, Recent, Workspace, Assistant, Analytics, Settings), `components/app/` (shell, sidebar, top bar, command search, upload dialog, document viewer, fields and text panels, chat panel, charts), `components/ui/` (shadcn/ui on Radix plus the Magic UI and Aceternity pieces), `hooks/queries.ts` (TanStack Query), `store/` (Zustand: UI/theme, workspace selection, upload queue), `lib/api.ts` (typed client, XHR upload with progress), `types/api.ts` (the API contract).

State split: server state in TanStack Query; the current page, highlight, zoom and overlay toggles in a Zustand workspace store (so a citation in the chat panel and a field in the data panel drive the same viewer); the upload queue in a Zustand store so uploads continue while the dialog is closed.

## Security and reliability

- Uploads: extension, declared MIME type and magic bytes must agree; size and page limits; encrypted and corrupt files refused; stored under a random UUID, never under the client's name; the original name is kept only as display text; path containment checked on every file read; decompression-bomb guard on image pixels.
- Search terms are escaped for `LIKE`; document ids are validated as 32 hex characters before any lookup.
- Responses carry `X-Content-Type-Options: nosniff`, `X-Frame-Options`, a referrer policy and a content security policy.
- Errors never leak stack traces; unexpected exceptions become a generic 500 and are logged.
- CORS is limited to the Vite dev origins.
- Processing failures are recorded on the document with a readable reason and can be retried with **Reprocess**.
- There is no authentication: the application is designed for a single local user. Do not expose it to a network as is.
