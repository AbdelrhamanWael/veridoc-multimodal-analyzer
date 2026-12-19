# Testing methodology

## Principles

- Tests use the **real** components: Tesseract, PyMuPDF, OpenCV, the two Hugging Face models, FAISS, SQLite and the FastAPI app through its HTTP interface. Nothing in the OCR, extraction or QA path is mocked.
- Test documents are the project's synthetic generator output (`backend/evaluation/synth.py`), whose ground truth is known by construction.
- The test database and storage are a temporary directory created before the app is imported (`tests/conftest.py`); the model warm-up thread is disabled so tests stay deterministic.
- Evaluation numbers are never typed by hand: `python -m evaluation.run_eval` writes `docs/evaluation.md` from measured runs.

## Suites (`backend/tests`)

| File | Covers |
|---|---|
| `test_vision.py` | Preprocessing decisions, back-mapping of boxes to the original frame (word centres inside the true box), OCR character error rate, rotated pages, native, rotated and scanned PDFs |
| `test_understanding.py` | Classification for all types on layouts A and B, field extraction against ground truth, evidence fields on every extracted value, `null` for missing values, transcript tables, label/value strategies, subtotal versus total |
| `test_nlp.py` | Chunk provenance, embedding normalisation and semantics, FAISS ranking and index deletion, multi-document search, extractive QA spans and sliding window |
| `test_integration.py` | The full invoice lifecycle through the API and deletion that leaves nothing behind |
| `test_integration_more.py` | Multi-page PDF with page references, scanned PDF, low-quality photo, unanswerable questions, document isolation, follow-up questions, list questions, suggestions, reprocess and duplicate submission, delete during processing, statistics, settings, model status |
| `test_templates.py` | Fillable purchase-order template (placeholders, form button captions, small caption rows above larger values, rate beside amount): placeholder detection, classification as invoice, no scaffolding reported as data, keywords that do not join words across table cells, and the type shares returned by the API. Each guard was switched off in turn to confirm the test fails without it. |
| `test_api_validation.py` | Upload validation (type, magic bytes, size, corrupt, encrypted, path traversal in file names), 404s, search/filter/sort/pagination, wildcard escaping, bulk delete, security headers, module-script MIME type |

Run: `cd backend; $env:PYTHONPATH="."; python -m pytest`.

## Browser end-to-end check

A Playwright script (`frontend/e2e/journey.mjs`) drives the built application in Chromium against a fresh data folder and checks, among other things: real upload progress and stage states, field click highlights the region inside the page frame, OCR box overlay, Text tab, editing a field persists across reload and can be restored, a citation click jumps to the highlight, an unanswerable question abstains, analytics and settings render real data, dark theme, 1024, 768 and 390 px widths in both themes with no horizontal overflow, and deletion removing the upload, the processed folder and the FAISS index. Console errors and failed requests are captured; the last run recorded none.

## Frontend static checks

`npx tsc -b` (strict, `noUnusedLocals`, `verbatimModuleSyntax`, `erasableSyntaxOnly`) and `npm run build`.

## What is not tested

- Real-world documents, handwriting, non-English text.
- Concurrent multi-user use (the application is single-user by design).
- Browsers other than Chromium, and screen readers (labels and roles are present but untested with one).
- Load and performance beyond the per-page timings reported in the evaluation.
