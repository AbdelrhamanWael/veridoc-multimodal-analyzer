# Veridoc: Intelligent Document Analyzer

Veridoc is a local AI document-intelligence platform. You upload an invoice, form, transcript or certificate (PDF, PNG or JPG). The system reads it, classifies it, extracts the key fields with evidence, and answers natural-language questions about it, always citing the page the answer came from or saying that it could not find one.

Everything runs on your machine on CPU. There are no paid APIs and no document ever leaves the computer.

> This is a university project. Read `docs/evaluation.md` before quoting any accuracy figure: all evaluation documents are synthetic and the limits are stated there.

## Features

- Upload with drag and drop, byte-level progress and five real processing stages (preprocessing, OCR, classification, extraction, indexing).
- Image preprocessing driven by measurement, not applied blindly: deskew, perspective correction, rotation (OSD), denoising, illumination and contrast correction, resizing, thresholding.
- PDFs: the native text layer is used when it is good enough; only pages without usable text are rendered and OCR'd.
- OCR (Tesseract) with word boxes and confidences, mapped back to the **original** page so highlights line up.
- Classification into invoice, form, university document, academic transcript, certificate, business document, or other, with an honest "other" when nothing matches.
- Structured extraction per type, each field carrying confidence, page, supporting text and the method that found it. Missing values are `null`, never invented.
- Question answering over the document: retrieval (MiniLM embeddings + FAISS), extractive transformer QA (DistilBERT-SQuAD), field and list routes, evidence cards with page references, and abstention.
- Workspace with three resizable panels: document viewer with highlight overlay, fields and recognized text, assistant. Click a field or a citation and the viewer jumps to the exact region.
- Edit any extracted value (persisted, restorable). The assistant uses the corrected value.
- Dashboard, all-documents library (search, filters, sort, bulk delete), analytics, settings, light and dark themes, responsive down to a phone.

## Architecture

```
React + TypeScript SPA  --HTTP/JSON-->  FastAPI  -->  SQLite (SQLAlchemy, Alembic)
                                          |
                                  background worker (1 thread)
                                          |
   preprocessing -> OCR / native text -> classification -> extraction -> chunking + embeddings -> FAISS
```

Full description in `docs/architecture.md`.

## Technology

| Area | Stack |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, SQLite (WAL), Uvicorn, pytest |
| Vision / OCR | OpenCV, Tesseract 5 via pytesseract, PyMuPDF |
| NLP | sentence-transformers `all-MiniLM-L6-v2`, `distilbert-base-cased-distilled-squad` (transformers + PyTorch CPU), FAISS |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS v4, shadcn/ui on Radix, Magic UI (number ticker, border beam), Aceternity UI (spotlight), Lucide, Motion, React Router, TanStack Query, Zustand, React Hook Form + Zod, Recharts, react-pdf (PDF.js), react-dropzone, Sonner |

## Prerequisites

- Windows 10/11 (developed and tested on Windows 11; the code is cross-platform but only Windows was tested)
- Python 3.11 or 3.12 (3.12 used; 3.14 was avoided because some wheels were not available)
- Node.js 20 or newer
- Tesseract OCR 5 (below)
- About 2 GB of free disk for PyTorch and the two models; internet access for the first install only

## Installation

### 1. Tesseract on Windows

Option A, with winget (may ask for administrator approval):

```powershell
winget install --id UB-Mannheim.TesseractOCR
```

Option B: download the installer from the UB Mannheim builds (https://github.com/UB-Mannheim/tesseract/wiki), keep the English data (`eng`) and the orientation data (`osd`) selected, and verify its checksum. Without administrator rights, run the installer with `/currentuser`; it then installs to `%LOCALAPPDATA%\Programs\Tesseract-OCR`, which Veridoc detects automatically (this is how the project was developed).

Check it with `tesseract --version` (5.x expected).

Veridoc finds `tesseract.exe` in `%LOCALAPPDATA%\Programs\Tesseract-OCR`, `C:\Program Files\Tesseract-OCR`, or on `PATH`. If you installed it elsewhere set `IDA_TESSERACT_CMD` (see `.env.example`).

### 2. Backend

```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scripts\activate
# CPU build of PyTorch first (small, no CUDA needed)
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
```

### 3. Models

The two Hugging Face models download automatically the first time they are needed. To fetch them now (recommended, so the first upload is fast):

```powershell
cd backend
$env:PYTHONPATH = "."
python scripts\download_models.py
```

After that you can set `IDA_MODELS_OFFLINE=true` to forbid any network access.

### 4. Frontend

```powershell
cd frontend
npm install
```

## Running

**One click:** double-click `start.bat` (or run `.\start.ps1`). It installs frontend packages and builds the UI if needed, starts the server and opens the browser as soon as it answers. Press Ctrl+C in its window to stop. Options: `-Port 8010`, `-NoBrowser`, `-Rebuild`. If Veridoc is already running it only opens the browser. The one-time setup below (Python environment, models, Tesseract) must be done first.

Manual, production-style, one process (FastAPI also serves the built UI):

```powershell
cd frontend
npm run build
cd ..\backend
.venv\Scripts\activate
python -m uvicorn app.main:app --port 8000
```

Open http://127.0.0.1:8000.

Development with hot reload (two terminals):

```powershell
# terminal 1
cd backend
.venv\Scripts\activate
python -m uvicorn app.main:app --reload --port 8000
# terminal 2
cd frontend
npm run dev          # http://localhost:5173, proxies /api to port 8000
```

Interactive API documentation: http://127.0.0.1:8000/docs

## Configuration

Settings come from environment variables with the prefix `IDA_` or a `.env` file in the project root. See `.env.example` for every option. User preferences (display name, preprocessing on/off, OCR layout mode, abstention thresholds) are changed in the app under Settings and are stored in the database.

## Sample usage workflow

Four synthetic, privacy-safe documents ship in `sample_documents/` (an invoice as a native PDF and as a skewed photo, a transcript, an application form scan, and a certificate as native and scanned PDF). `sample_documents/ground_truth/` has the expected values.

1. Start the app and click **Upload document**. Drop `invoice_photo.jpg` and `transcript.pdf`.
2. Watch the five stages complete, then click **Open**.
3. In the workspace, click **Total amount** in the Analysis tab: the viewer highlights the value on the page. Switch to **Processed** to see the corrected image and the preprocessing steps in the page info popover. Toggle **OCR boxes**.
4. Ask "What is the total amount?" in the assistant, then click the citation: the page jumps to the evidence.
5. Ask "Which airline operated the flight?": the assistant answers that it could not find this and shows the closest passages instead of guessing.
6. Edit a field (pencil icon), reload the page: the correction persists. Use **Restore** to bring back the extracted value.
7. Delete the document: the file, rows, processed images and search index are all removed.

A step-by-step script for a live demonstration is in `docs/PROJECT_REPORT.md`.

## Tests

```powershell
cd backend
$env:PYTHONPATH = "."
python -m pytest                    # full suite, about 1 minute (uses the real OCR and models)
python -m evaluation.run_eval       # regenerates docs/evaluation.md from real runs (about 3 minutes)
cd ..\frontend
npx tsc -b ; npm run build
```

## Public demo (interface on Vercel, backend on this computer)

Only the static interface can live on Vercel. The backend (Tesseract, PyTorch models, FAISS, SQLite, uploaded files) needs a normal server or container, and Hugging Face now requires a paid PRO plan for Docker Spaces. The free way to make the Vercel link work is to serve the backend from this computer through a tunnel:

```powershell
.\start-demo.ps1          # or double-click start-demo.bat
.\start-demo.ps1 -Stop    # turn it off
```

What it does: starts a **separate, empty** backend on port 8010 (its own data folder under `%LOCALAPPDATA%\Veridoc\demo-data`, wiped on every start, so the documents in `storage\` are never exposed), opens a free tunnel (localhost.run over SSH, no account), builds the interface and deploys it to Vercel. The interface reads the backend address from `/config.js` when the page loads (empty by default, meaning same origin), so the script keeps running as a watcher: when the tunnel's address rotates or the tunnel drops, it reopens it and republishes only `config.js` (about a minute in total, 38 s in the one test). A page that is already open recovers on its own: when a request cannot connect it re-reads `config.js` and retries once at the new address, and **Try again** works without a reload. Until the new address is published (the gap) it shows "The demo server is not reachable right now". Leave the window open while the demo should be up; `-Stop` ends everything. It needs the computer on, `npx vercel login` done once, and the Vercel project folder named at the top of the script.

Be aware: there is no sign-in, so while it runs anyone with the Vercel link can upload to this computer and see what others uploaded; the free tunnel is shared and slow; the hosted build shows a "Public demo" notice instead of "Runs locally". Without a running backend the hosted page loads and every action shows "Cannot reach the analysis server".

To host the backend on a real server instead, set `window.__VERIDOC_API__` in `config.js` (or build with `VITE_API_BASE=https://your-backend/api`) and allow the Vercel origin on the backend with `IDA_CORS_ORIGINS='["https://your-app.vercel.app"]'`. `IDA_FRAME_ANCESTORS` controls who may embed the app in a frame (nobody by default). A tested Dockerfile for that (Linux, Tesseract 5.5, models pre-downloaded, 4.8 GB image) was built during this work and is not part of the repository.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| "Tesseract OCR is not installed or not found" in the document error | Install Tesseract (above) or set `IDA_TESSERACT_CMD`. Settings > Models shows the OCR engine state. |
| First document takes about 10 seconds longer | The models load lazily. Keep `IDA_WARMUP_MODELS=true` or press **Load now** in Settings > Models. |
| `Could not reach the server` in the UI during development | The backend is not running on port 8000, or the Vite dev server was started before it. |
| PDF pages stay blank | Hard-refresh. A server that serves `.mjs` as `text/plain` blocks the PDF.js worker; Veridoc registers the correct type at startup. |
| `pip install` fails for torch | Use the CPU index URL above and Python 3.11/3.12. |
| A scanned page reads poorly | Try Settings > Processing > OCR page layout mode "Single block", then **Reprocess**. |
| Upload rejected | Only PDF, PNG and JPG up to 25 MB (60 pages) are accepted; encrypted and corrupt files are refused with a reason. |

## Project layout

```
backend/app        FastAPI app: api/, core/, database/, models/, schemas/, services/, workers/, utils/
backend/tests      pytest suite (unit and integration, real OCR and models)
backend/evaluation synthetic document generator, metrics and run_eval.py
frontend/src       React app: pages/, components/, hooks/, store/, lib/, types/
sample_documents   synthetic demo documents and ground truth
docs               architecture, database, API, methodology, testing, evaluation, final report
storage            runtime data (git-ignored)
```
