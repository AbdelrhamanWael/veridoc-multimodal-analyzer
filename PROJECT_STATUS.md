# Project status (resume point)

Updated 2026-12-14. Nothing is committed to git; the home directory is a git repository and commits are left to the owner.

## Done and verified
- Analysis panel redesign (2026-12-15): the workspace "Fields" tab is now "Analysis" (type description, close-call runner-up, summary, key details list with a low-confidence flag, one collapsed "not found" group, courses grouped by term, other entities). Backend: placeholder and caption-row guards, purchase-order classification, type shares in the detail API. Full pytest and the browser journey re-run after the change (below). Existing documents keep their old results until Reprocess is pressed.
- Backend: 92 pytest tests pass (`cd backend; $env:PYTHONPATH="."; python -m pytest`).
- Evaluation: `python -m evaluation.run_eval` runs in about 3 minutes and writes `docs/evaluation.md` and `docs/evaluation_results.json`. The first held-out (layout C) run is frozen in `backend/evaluation/frozen/`.
- Frontend: `npx tsc -b` clean, `npm run build` succeeds (output in `frontend/dist`, served by the backend).
- Browser journey (`frontend/e2e/journey.mjs`): 17 of 17 steps, 0 console errors, 0 failed requests.
- Docs: `README.md`, `.env.example`, `PROJECT_PLAN.md`, `docs/architecture.md`, `database.md`, `api.md`, `methodology.md`, `testing.md`, `evaluation.md`, `PROJECT_REPORT.md`.
- Sample documents with ground truth in `sample_documents/`.

## How to run
Double-click `start.bat` (or `.\start.ps1`), after the one-time setup in the README. Manual short form: `cd frontend; npm run build`, then `cd backend; .venv\Scripts\activate; python -m uvicorn app.main:app --port 8000`, open http://127.0.0.1:8000.

## Open items (see report sections 15 and 16)
- Vercel: the interface is live at https://veridoc-eosin.vercel.app. It works only while `start-demo.ps1` is running: that serves a separate, empty backend from this computer through a free localhost.run tunnel and republishes only `config.js` (the interface reads the backend address at load time) whenever the address rotates; the script stays open as a watcher. Self-heal tested: tunnel killed, live page pointed at a new working address after 38 s (see the README section "Public demo"). Verified through the live link: upload, processing in about 25 s, fields and PDF page shown, no console or CORS errors (the only failed requests were GETs cancelled by navigation). Hugging Face refused a free Docker Space (402, PRO needed); a Cloudflare quick tunnel was tried first and never published its DNS name (error 1016 after 10 minutes). Slow, shared and public with no sign-in: use sample files only.
- Real-document evaluation; trained classifier or extractor; authentication; second OCR engine; accessibility audit; cross-browser testing; Docker/CI; multi-document questions in the UI.
- The Playwright journey script is in `frontend/e2e/` (see its README; run it only against a throw-away data folder).
- `storage/` holds runtime data and logs and is git-ignored.
