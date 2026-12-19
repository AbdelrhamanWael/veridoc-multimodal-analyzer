# Veridoc: what it is, what it uses, and why

Veridoc (the Intelligent Document Analyzer) reads a PDF or image, decides what kind of document it is, extracts the key fields, and lets you search it and ask questions about it. It runs on your own computer, with no paid AI service. The same overview is published as a Claude doc: https://claude.ai/artifact/6i8S4qiNezJBqvK8Qp1yp8

## What was built

- Upload with validation (extension, MIME type, magic bytes, size, encryption), one file at a time.
- Reading: digital PDFs from their text layer, scans and photos through OpenCV clean-up and Tesseract OCR.
- Understanding: classification (invoice, form, university document, academic transcript, certificate, business document, other) and field extraction with page and box evidence.
- Search and a per-document assistant that answers with the proving passage, or says it could not find the answer.
- Field corrections, an Analysis panel, Analytics, Settings.
- `start.bat` one-click launcher, a Vercel-hosted interface, and a public demo backed by a free tunnel (`start-demo.bat`).

## Architecture

```
Browser (React)  --/api-->  FastAPI (one process)  -->  SQLite (WAL) + files + one FAISS index per document
                            worker thread runs the pipeline
Public demo: Browser on Vercel (static) --HTTPS--> free localhost.run tunnel --> demo backend (port 8010, empty data)
```

## Pipeline

1. Preprocessing (OpenCV): measures noise, skew, lighting, contrast; corrects only what the numbers justify. Skipped for pages with a usable native text layer.
2. OCR (Tesseract 5): reads the better of the gray or binary variant; retries when confidence is low.
3. Classification: weighted rules (0.65) plus zero-shot MiniLM embedding similarity (0.35); abstains to "other" below 0.22.
4. Extraction: label/value matching over table cells with fixed strategy weights; a missing value stays empty, never guessed.
5. Indexing: line-aware chunks (about 90 words), MiniLM embeddings, FAISS.

Questions are routed: summary, list, field, then retrieval plus DistilBERT extractive QA with refusal rules (retrieval 0.20, type check, key-term check, span probability 0.10).

## Technology and why

| Choice | Why |
| --- | --- |
| FastAPI, Pydantic 2 | Typed JSON API, automatic validation, serves the built UI too |
| SQLite (WAL), SQLAlchemy 2, Alembic | Single local user, CPU-bound work; no server to install |
| PyMuPDF | Native text with word boxes, fast rendering for scans |
| OpenCV, Pillow, NumPy | Measured, conditional corrections and one composed homography so all boxes map to the original page |
| Tesseract 5 (pytesseract) | Free, runs offline; behind an `OCREngine` interface so it can be replaced |
| MiniLM (sentence-transformers) | Small, fast embeddings for classification prototypes and retrieval |
| DistilBERT SQuAD (transformers) | Small extractive QA model; answers are always spans that exist in the document |
| FAISS (faiss-cpu) | Exact cosine search, one index per document so deleting a document deletes its index |
| React 19, Vite, TypeScript, Tailwind 4, shadcn/ui | Fast typed UI with accessible components |
| TanStack Query, Zustand | Server state vs. local UI state kept separate |
| react-pdf, react-resizable-panels | Viewer with evidence boxes on the untouched page; three-panel workspace |
| Vercel + localhost.run tunnel | Vercel hosts only static files, so the OCR/AI backend stays on the owner's computer |

Rules plus embeddings are used instead of a trained classifier because no labelled real documents were available; a model trained on generated documents would only learn the generator.

## Measured results (synthetic documents only)

- 92 backend tests pass; the 17-step browser journey passes with no console errors.
- Classification accuracy 1.000 and extraction F1 1.000 on the synthetic native-text regression set. This set shares an author with the rules, so it is a regression check, not an independent measurement (a third layout first scored F1 0.937 before fixes).
- Degraded scans (48 pages): character error 0.0485, word error 0.1727; extraction after OCR P 0.918 / R 0.811 / F1 0.861 (was 0.922 / 0.758 / 0.832 before the damaged-course-row recovery; that fix was developed on the same scans, so it is partly in-sample).
- Independent set (11 documents, separate templates and wording, run once at shipped thresholds): classification 1.00, extraction F1 0.792 (native 0.944, scans 0.414), answerable questions coverage 0.84 / accuracy 0.76, 3 false answers on 26 absent-field or cross-type questions. Fixes made after that run lifted accuracy to 0.84 and cut false answers to 2, but those later numbers are no longer independent. See `docs/evaluation_independent.md`.
- QA: 51 of 51 answerable questions correct, 0 false answers on 90 unanswerable ones.

These describe the project's synthetic layouts, not real-world documents. See `docs/evaluation.md`.

## Limits

English only, no handwriting, extractive answers only, uncalibrated scores, no sign-in (single user). The public demo is available only while the owner's computer and scripts are running, and anyone with the link can see uploads.
