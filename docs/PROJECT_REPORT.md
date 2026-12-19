# Final project report: Veridoc, Intelligent Document Analyzer

Date of this report: 2026-12-14. Everything stated as measured was measured by the commands listed in section 13; everything not run is listed in sections 15 and 16.

## 1. Project overview

Veridoc is a local, CPU-only document-intelligence web application. A user uploads an invoice, form, transcript, certificate or similar document (PDF, PNG, JPG). The backend preprocesses images, extracts text (native PDF text first, Tesseract OCR only where needed), classifies the document, extracts structured fields with evidence, builds a vector index, and answers natural-language questions with the supporting passage and page, or states that the answer is not in the document. The React frontend shows the document with highlighted evidence, the extracted fields (editable), the recognized text and an assistant.

No paid API is used and no document leaves the machine.

## 2. Final system architecture

See `docs/architecture.md`. In short: React SPA -> FastAPI -> SQLite (SQLAlchemy, Alembic) with a single background worker running the pipeline preprocessing -> OCR/native text -> classification -> extraction -> chunking, embeddings and FAISS indexing; files on disk under `storage/`. All coordinates are normalised to the original page frame.

## 3. Technologies used

Backend: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, SQLite (WAL), Uvicorn, pytest. Vision/OCR: OpenCV, Tesseract 5.4, pytesseract, PyMuPDF, Pillow. NLP: sentence-transformers (`all-MiniLM-L6-v2`), transformers with `distilbert-base-cased-distilled-squad` on PyTorch CPU, FAISS. Frontend: React 19, TypeScript, Vite, Tailwind CSS v4, shadcn/ui on Radix, Magic UI (number ticker, border beam), Aceternity UI (spotlight), Lucide, Motion, React Router, TanStack Query, Zustand, React Hook Form with Zod, Recharts, react-pdf (PDF.js), react-dropzone, Sonner.

## 4. Frontend implementation

Pages: Overview (hero, stat cards with number tickers, uploads chart, document-type chart, recent documents), All documents (grid and table, search, type/status filters, sort, pagination, selection and bulk delete with confirmation), Recent (grouped by day), Workspace, AI assistant, Analytics (eight charts from real stored data, each with a hidden data table for assistive technology), Settings (general, appearance, processing, assistant thresholds, model status with load buttons, storage and about).

Workspace: three resizable panels (viewer, data, assistant) on large screens and tabs on small ones. The viewer renders PDFs with PDF.js and images natively, with page navigation and thumbnails, zoom (buttons and Ctrl+wheel), drag to pan, an Original/Processed switch showing the corrected image, an OCR word-box overlay coloured by confidence, and an animated highlight box for the selected field, text line or citation. The data panel has an Analysis tab (document type with a plain-language description, the match score and a runner-up type when the call is close, the generated summary, how the text was read, a compact list of key details with confidence and a "check this value" flag on low-confidence ones, a single collapsed group for fields that are not in the document, courses grouped by term, and the other detected entities; every value can be edited, restored and shown on the page) and a Text tab (recognized text per page, click a line to highlight it). The assistant shows suggested questions, answers with citation cards (the answer span is marked; a click jumps the viewer to the evidence), a "model score" label for transformer answers, an explicit "no answer found" state with the closest passages, copy, ask-again and clear.

Application shell: collapsible sidebar, top bar with breadcrumbs, a Ctrl+K command search over documents, an activity popover, theme menu and profile menu. Upload is a global dialog (drag and drop, client-side validation, real byte progress via XHR, the five real pipeline stages polled from the backend, retry and remove). Light is the default; dark has its own palette; the theme is stored in the browser. Chart colours come from a palette validated with the dataviz skill's checker; status colours always pair with an icon or label.

State: server data in TanStack Query, workspace selection and the upload queue in Zustand, forms with React Hook Form and Zod. Heavy pages (PDF viewer, charts, settings) are lazy-loaded.

## 5. Backend implementation

FastAPI application with thin routes and services (see `docs/api.md`). Upload validation (extension, MIME type, magic bytes, size, page count, corruption, encryption, path traversal), a persistent five-stage pipeline with per-stage timings, a worker with duplicate-submit protection, restart recovery (at most 3 attempts) and clean cancellation when a document is deleted mid-processing, runtime settings in the database, statistics, model status and warm-up, an orphan-file sweep at startup, security headers including a content security policy. Alembic migration `0001` creates six tables (`docs/database.md`).

## 6. OCR and computer vision

See `docs/methodology.md` sections 1 to 4. Measured analysis (noise, unevenness, contrast, skew, perspective, orientation) decides which corrections run; geometric corrections compose into one homography so boxes map back to the original frame. PDFs use native text when usable and OCR only the other pages. Tesseract is read in two image variants with an OCR-in-the-loop choice, and an unread-ink check recovers columns that automatic page segmentation drops. Lines are rebuilt geometrically so labels and values share rows.

## 7. NLP and transformers

`all-MiniLM-L6-v2` embeddings (zero-shot classification prototypes, chunk and question vectors, field-intent fallback) and `distilbert-base-cased-distilled-squad` (extractive QA with a sliding window, plus a guarded fallback for fields the rules miss). Both are lazy-loaded, configurable by environment variable, downloaded once and cached.

## 8. Document classification

Weighted rules (0.65) blended with zero-shot embedding similarity to type prototypes (0.35), abstaining to "other" below a floor. Not trained. The confidence shown is a relative softmax match score, labelled as uncalibrated.

## 9. Information extraction

Label/value association over reconstructed cells with seven ranked strategies and fixed weights, type validators, subtotal/total disambiguation, course-table parsing, generic entities, sections and topics, and a grounded summary. Every field stores confidence (a labelled heuristic), page, supporting text, method and boxes; missing values are `null`.

## 10. Retrieval and question answering

Line-aware chunks with provenance, MiniLM embeddings, a FAISS index per document, a small lexical boost, routing to summary, list, field or transformer paths, and abstention built from retrieval similarity, a question-type check (including a currency check for money questions), a question-term support check and the span probability. Every answer carries evidence with page and boxes; user corrections are used in answers.

## 11. Database design

Six tables: `documents`, `document_pages`, `extracted_fields`, `document_chunks`, `chat_messages`, `app_settings`, with cascading deletes. Details in `docs/database.md`.

## 12. Implemented features

Everything in sections 4 to 11, and: upload of PDF, PNG and JPG; multi-page PDFs with page references; scanned and mixed PDFs; reprocessing; bulk delete; field edit with persistence and restore; per-document conversation history with follow-up handling; suggested questions generated from the document's own fields; analytics; settings that actually change behaviour (preprocessing on/off, OCR layout mode, QA fallback, thresholds); the four required synthetic sample documents (plus a photographed invoice and a scanned certificate) with ground truth.

## 13. Test results

| Check | Result | How to reproduce |
|---|---|---|
| Backend tests | **92 passed** in about 60 s (real OCR and models, no mocks in the AI path) | `cd backend; $env:PYTHONPATH="."; python -m pytest` |
| TypeScript | `tsc -b` clean | `cd frontend; npx tsc -b` |
| Production build | succeeds | `npm run build` |
| Browser end-to-end (Playwright, Chromium) | **17 of 17 steps passed**, 0 console errors, 0 failed requests on the final run; the earlier runs found two real defects (see below) | `frontend/e2e/journey.mjs`, described in `docs/testing.md` |

Defects found by testing and fixed during development. **Found by the browser journey:** Windows served `.mjs` as `text/plain`, so PDF.js could not start in the served build; a notifications query used a sort key the API rejects (422); two controls shared an accessible name (a test-selector problem, fixed by renaming one). **Found by the backend tests:** a document deleted mid-processing left processed files behind; an unknown `/api/...` path returned the HTML shell with status 200 instead of a JSON 404. **Found by walking the demo script through the API after the evaluation:** any question of five words or fewer was treated as a follow-up and inherited the previous question for retrieval, so "Which airline operated the flight?" asked right after "Which courses are listed?" returned `DELTA` instead of abstaining. The follow-up rule is now narrower (three words or fewer, an explicit continuation such as "and ...", or a pronoun reference), the regression test fails on the old rule and passes on the new one, and the evaluation now includes a measure for unanswerable questions asked right after another question (0 false answers out of 90 after the fix; the same questions asked standalone had never shown the problem). Each has a regression test where one is practical.

The Definition-of-Done scenario (21 steps) was exercised in the browser with real uploaded files: upload, stages, viewer, fields, Text tab, question with page evidence, citation jump, correction persisting after reload, deletion leaving no row, file, processed folder or FAISS index.

## 14. AI/ML evaluation results

Full tables, protocol and caveats are in `docs/evaluation.md` (generated by `python -m evaluation.run_eval`, about 3 minutes). All documents are synthetic. Headline numbers:

| Measure | Result |
|---|---|
| Classification, native PDFs (layouts A and B, development, 140 documents) | accuracy 1.000 |
| Classification, layout C (70 documents; a regression set, not independent) | accuracy 1.000 |
| Extraction F1, layouts A and B (development) | 1.000 |
| Extraction F1, layout C **first run, before any fix** (the honest held-out figure) | **0.937** (P 0.965, R 0.911) |
| Extraction F1, layout C after fixes made because of that run | 1.000 (no longer a held-out measurement) |
| OCR on 48 degraded scans (clean, skew, noise, lighting, low resolution, photo) | CER 0.0485, WER 0.1727; clean 0.006 / 0.027; photo 0.095 / 0.318 |
| Classification on the OCR text | accuracy 1.000 |
| Extraction on the OCR text | P 0.922, R 0.758, F1 0.832 (clean 0.983, noise 0.712, photo 0.792) |
| QA, full pipeline, 51 answerable questions on layout C | accuracy 1.000, every answer with evidence and correct grounding |
| QA, transformer only (router disabled) | accuracy 0.608, precision when answered 0.775 |
| QA at the thresholds the application ships with (retrieval 0.20, span 0.10), same held-out questions | full pipeline accuracy 1.000, 0 false answers; transformer only: accuracy 0.608, answered 0.745, precision when answered 0.816 |
| Unanswerable questions asked right after another question (follow-up path, shipped thresholds) | 0 false answers out of 90 (after the fix described in section 13) |
| Unanswerable questions (90) | abstained on all 90 in both threshold configurations; first run 0.933 (6 false answers) before two gates were added |
| Cross-type questions | abstained on 18 of 18 (first run 14 of 18) |

How to read them: perfect scores on native-text synthetic PDFs come from a generator and rules that share an author. The scan-based extraction recall (0.758), the transformer-only QA accuracy (0.608), the table recall on scans (courses 0.43) and the photo OCR error rates are the more realistic indicators. The abstention figures are not independent of the questions used to design the gates. The QA model's span score did not help calibration: the dev-optimal span threshold was 0.0, so the QA rows above marked as "full pipeline" and "transformer only" use 0.20/0.0 and the shipped-default row (0.20/0.10) is reported separately.

## 15. Known limitations

- Only synthetic documents were evaluated; real documents, handwriting and non-English text were not.
- Rules and layouts were written by the same person; extraction is brittle to unseen label wording and layouts.
- Tables (course lists) from noisy or photographed scans are the weakest extraction (recall 0.43 on degraded scans).
- Classification, extraction and QA scores are uncalibrated heuristics.
- The extractive QA model cannot compute or combine facts; unanswerable detection depends on hand-built gates, not on the model.
- Follow-up handling is a heuristic (very short fragments, "and ...", pronoun references); an unusual phrasing can still be treated as standalone or, rarely, as a follow-up.
- Single user, no authentication; not suitable for exposure to a network as is.
- One worker thread: documents are processed one at a time (about 1 to 3 s per page after the models are loaded).
- Browser testing covered Chromium only, at 1440, 1024, 768 and 390 px wide in both themes; no other browser, no screen reader.
- The UI exposes question answering for one document at a time; the answering engine itself supports several documents but that path has only unit coverage.
- Only Tesseract is implemented behind the OCR interface.

## 16. Remaining tasks (not done)

- Evaluate on real, consented documents and re-tune; report the difference from the synthetic results.
- Train or fine-tune a classifier and a field extractor (for example a layout-aware transformer) once labelled data exists.
- Add authentication and per-user storage if it is ever deployed beyond a single machine.
- Add a second OCR engine behind the existing interface and compare.
- Accessibility audit with assistive technology; cross-browser testing.
- Docker packaging and a CI pipeline.
- Multi-document questions in the UI.

## 17. Installation and execution

See `README.md` (Tesseract on Windows, backend, models, frontend, running, configuration, troubleshooting).

## 18. Step-by-step university demonstration

Preparation (once): follow the README, run `npm run build`, start the backend, open http://127.0.0.1:8000. Optionally open Settings > Models and press **Load now** for the two models so the first answer is instant.

1. **Overview.** Show the empty dashboard and the Ctrl+K search. Mention: runs locally, no paid API.
2. **Upload.** Click Upload document. Drop `sample_documents/invoice_photo.jpg`, `transcript.pdf` and `application_form_scan.png`. Point out the real progress bar and the five stages with their measured durations. Try dropping a `.txt` file to show validation.
3. **Photo invoice.** Open `invoice_photo.jpg`. Switch **Original / Processed** to show the corrected image; open the **Page details** (i) button, which lists the preprocessing that was actually applied to this photo (perspective correction, illumination flattening, median denoise; deskew appears only on pages that need it). Toggle **OCR boxes** (colour = confidence).
4. **Fields and evidence.** Click **Total amount**: the viewer highlights the value on the original photo even though OCR ran on the corrected image (the single-homography mapping). Expand the field to show supporting text, method and the heuristic confidence. Open the **Text** tab and click a line.
5. **Digital versus scanned.** Open `transcript.pdf` (native text layer, no OCR) and compare the Page info with the photo. Show the course table and click a row.
6. **Ask.** In the assistant ask "What is the total amount?", then click the citation card. Ask "Which courses are listed?" on the transcript. Ask an unanswerable question ("Which airline operated the flight?") and show the explicit refusal with the closest passages. Point out the "model score" label and what it is not.
7. **Correct a value.** Edit a field, reload the page (it persists), ask the question again (the corrected value is used), press Restore.
8. **Analytics and settings.** Show the charts built from the demo's own data, the model status page and the assistant thresholds. The shipped defaults are retrieval 0.20 and span 0.10; explain that the evaluation swept both on development documents, that the span score separates answerable from unanswerable questions poorly, and that results at 0.0 and 0.10 are both reported in `docs/evaluation.md`.
9. **Dark theme and phone width.** Switch the theme; resize the window to show the tabbed workspace.
10. **Delete.** Delete a document and explain that the file, rows, processed images and vector index are removed.
11. **Limits.** Open `docs/evaluation.md`: state that the data is synthetic and walk through the caveats section.
