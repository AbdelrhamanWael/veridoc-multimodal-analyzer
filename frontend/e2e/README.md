# Browser end-to-end journey

A Playwright script that drives the built application in Chromium through the whole user journey (upload with stages, viewer highlight, text tab, field edit and restore, citation jump, abstention, analytics, settings, dark theme, tablet and phone widths, deletion leaving no files) and records console errors and failed requests.

It deletes documents, so run it against a **throw-away data folder**:

```powershell
# terminal 1: a clean server
cd backend
$env:IDA_DATA_DIR = "C:\temp\veridoc_e2e"        # must not be your real data
python -m uvicorn app.main:app --port 8000
# terminal 2
cd frontend
npm run build                                       # if not built yet
npm i --no-save playwright ; npx playwright install chromium
$env:DATA_DIR = "C:\temp\veridoc_e2e"
$env:SAMPLES_DIR = (Resolve-Path ..\sample_documents)
node e2e\journey.mjs
```

Environment variables: `BASE_URL` (default http://127.0.0.1:8000), `SAMPLES_DIR`, `DATA_DIR` (the server's data folder, used to check that deletion removes files), `SHOTS_DIR` (screenshots).
