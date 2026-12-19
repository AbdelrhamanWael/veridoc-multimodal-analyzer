# Veridoc - Intelligent Document Analyzer: Project Plan

Local-first document intelligence platform: image/PDF in, OCR + structure + classification + extracted fields + semantic search + evidence-grounded question answering out. No paid APIs; all models run locally.

## 1. Repository analysis (Phase 1 result)
- Greenfield: no existing implementation. Project root `~/intelligent-document-analyzer`.
- Environment: Windows 11, no admin. Python 3.12 venv (3.14 default was rejected: torch/faiss wheel risk), Node 24, Tesseract 5.4 installed per-user at `%LOCALAPPDATA%\Programs\Tesseract-OCR` (eng + osd data), torch 2.15 CPU.
- Frontend scaffold: Vite 8 + React 19 + TypeScript + Tailwind v4 + shadcn/ui. TypeScript 7 (native) has no `baseUrl`; the `@/*` alias uses `paths` only.

## 2. Architecture
```
React (Vite) --/api--> FastAPI --> services (pure Python, no HTTP imports)
                          |            image_processing (OpenCV) / pdf_service (PyMuPDF) / ocr_service (Tesseract behind OCREngine interface)
                          |            classification / extraction / layout (label-value geometry)
                          |            chunking / embedding (MiniLM) / retrieval (FAISS, one index per document) / question_answering (DistilBERT-SQuAD)
                          +--> SQLite (SQLAlchemy 2, Alembic) + storage/{uploads,processed,vector_store}
              background worker: ThreadPoolExecutor, stage + status persisted to DB on every transition
```
Key decisions
1. Coordinates: every word/line/field box is stored normalised (0..1) **in the original document frame** (OCR boxes are mapped back through the inverse of the cumulative geometric transform: resize/perspective/rotate/deskew), so overlays align with the original file at any zoom.
2. PDFs: native text via PyMuPDF per page; a page falls back to OCR only if native text is insufficient. Page-level provenance (`native` | `ocr`) is stored.
3. Preprocessing is analysis-driven (brightness, contrast, noise, unevenness, skew, perspective), not blanket. OCR-in-the-loop: if mean OCR confidence is low, the alternative preprocessing variant is tried and the better one kept.
4. Classification: weighted keyword/regex features + zero-shot embedding similarity to category prototypes (MiniLM). It is **not trained**; it is evaluated on a labelled synthetic set and reported as such.
5. Extraction: per-category rules over layout-aware lines (same-line, right-neighbour, below-neighbour label->value) plus optional transformer-QA fallback for missing key fields (accepted only above a score threshold). Every field: value, confidence (documented heuristic, not calibrated probability), page, supporting text, method, boxes. Missing = null.
6. QA: retrieval (FAISS cosine over MiniLM chunk embeddings) -> extractive DistilBERT-SQuAD over top chunks. Router handles field lookups (from stored/corrected fields), list questions (entities), summary questions (extractive), else retrieval+QA. Unanswerable returned when retrieval similarity or span score is below threshold. Displayed score is the model's own span probability; nothing is invented.
7. Multi-document ready: retrieval/QA services take a list of document ids; HTTP exposes per-document chat (history stored per document, never mixed).
8. Security: extension + MIME + magic-byte checks, size limit, uuid stored names, resolved-path containment checks, PDF page cap, pixel cap, localhost CORS, no document text in logs. Deletion removes DB rows, files, processed images and the FAISS index.

## 3. Phases and milestones
| # | Phase | Milestone / exit test |
|---|-------|----------------------|
| 1 | Repo analysis, plan | this file, `PROJECT_STATUS.md` |
| 2 | Backend foundation | upload/list/get/delete API, DB models, validation; pytest green |
| 3 | Image processing + OCR | preprocessing + PDF + Tesseract with boxes/confidence; CER/WER measured on degraded synthetic scans |
| 4 | Understanding | classification + extraction on 6 categories; P/R/F1 measured |
| 5 | NLP + QA | chunking, embeddings, FAISS, QA, router, citations; answerable + unanswerable tests |
| 6 | Stats/settings APIs | dashboard, analytics, settings, model status |
| 7 | Frontend | design system, shell, dashboard, documents, upload, workspace, assistant, analytics, settings, light/dark, responsive |
| 8 | Integration | full journey in a real browser (Playwright), console clean, screenshots both themes and breakpoints |
| 9 | Docs + final report | README, docs/*, evaluation report from real runs |

## 4. Dependencies
Backend: fastapi, uvicorn, sqlalchemy, alembic, pydantic-settings, opencv-python-headless, pytesseract, pymupdf, pillow, numpy, torch (CPU), transformers, sentence-transformers, faiss-cpu, scikit-learn, reportlab (test/sample generation), pytest, httpx.
Frontend: react, react-router, @tanstack/react-query, zustand, react-hook-form, zod, tailwindcss v4, shadcn/ui (+radix), motion, recharts, react-pdf (pdfjs), react-dropzone, sonner, lucide-react; Magic UI + Aceternity UI components added selectively (copy-in registry components).
Models: `sentence-transformers/all-MiniLM-L6-v2` (~90 MB), `distilbert-base-cased-distilled-squad` (~260 MB), both lazy-loaded, configurable via env.

## 5. Acceptance criteria
The 21-step Definition of Done in the master spec passes with real uploaded documents (invoice image/PDF -> OCR -> class -> fields -> embeddings -> viewer -> question with page evidence -> edit field persists -> delete leaves no rows/files/index). Plus: pytest green, evaluation script run with numbers recorded in `docs/evaluation.md`, frontend `tsc -b` + build clean, no console errors, both themes, 4 breakpoints.

## 6. Risks
| Risk | Mitigation |
|------|-----------|
| Synthetic eval data is optimistic (I write both templates and rules) | Hold out unseen layout variants for evaluation; state the limitation in the report |
| Extractive SQuAD model cannot say "no answer" | Retrieval similarity + span score thresholds; abstain by default; measured on unanswerable questions |
| Tesseract speed/quality on photos | analysis-driven preprocessing, OCR-in-the-loop fallback, DPI/size caps |
| Model download/first-load latency | download script, lazy singletons, status shown in Settings |
| No admin rights / Windows paths | per-user Tesseract, auto-detect path + `TESSERACT_CMD` env |
| Frontend scope | shared components, real data only, verified with Playwright |

## 7. Outcome (2026-12-14)
| # | Phase | Status |
|---|-------|--------|
| 1-6 | Backend, vision/OCR, understanding, NLP/QA, stats/settings | Done; 84 backend tests pass; evaluation run from real code (`docs/evaluation.md`) |
| 7 | Frontend | Done; all pages listed in section 3 implemented; `tsc -b` and build clean |
| 8 | Integration | Done for Chromium at 1440, 1024, 768 and 390 px (browser journey, both themes); no other browser tested |
| 9 | Docs and report | Done: `README.md`, `docs/*`, `docs/PROJECT_REPORT.md` |

Risks as they turned out: the synthetic-data optimism was real (held-out layout C scored extraction F1 0.937 on first contact against 1.000 on development layouts); the SQuAD model's own score did not help abstention, which instead relies on retrieval similarity and two hand-built gates; Windows MIME handling of `.mjs` broke PDF rendering until fixed. See the report for limitations and remaining work.
