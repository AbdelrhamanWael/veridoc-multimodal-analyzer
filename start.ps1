<#
.SYNOPSIS
  Starts Veridoc and opens it in the browser.

.DESCRIPTION
  1. Installs frontend packages if node_modules is missing.
  2. Builds the frontend if the build is missing or older than the sources.
  3. Starts the backend (which also serves the built UI) in this window.
  4. Opens the browser as soon as the server answers.
  Press Ctrl+C in this window to stop the server.

  If Veridoc is already running on the port, it just opens the browser.

.PARAMETER Port       Port to listen on (default 8000).
.PARAMETER NoBrowser  Do not open the browser.
.PARAMETER Rebuild    Force a frontend rebuild.
#>
param(
    [int]$Port = 8000,
    [switch]$NoBrowser,
    [switch]$Rebuild
)

$ErrorActionPreference = 'Stop'
$Root     = $PSScriptRoot
$Backend  = Join-Path $Root 'backend'
$Frontend = Join-Path $Root 'frontend'
$Python   = Join-Path $Backend '.venv\Scripts\python.exe'
$Url      = "http://127.0.0.1:$Port"
$Health   = "$Url/api/health"

function Say([string]$m)  { Write-Host "[veridoc] $m" -ForegroundColor Cyan }
function Fail([string]$m) { Write-Host "[veridoc] $m" -ForegroundColor Red; exit 1 }

function Test-Veridoc {
    try { $r = Invoke-RestMethod -Uri $Health -TimeoutSec 2; return ($r.status -eq 'ok') } catch { return $false }
}

# ---- already running? just open it
if (Test-Veridoc) {
    Say "Already running at $Url"
    if (-not $NoBrowser) { Start-Process $Url }
    exit 0
}
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    Fail "Port $Port is used by another program. Run again with a different port:  .\start.ps1 -Port 8010"
}

# ---- prerequisites
if (-not (Test-Path $Python)) {
    Fail ("The backend environment is missing ($Python).`n" +
          "  One-time setup (see README, 'Installation'):`n" +
          "    cd backend; python -m venv .venv; .venv\Scripts\activate; pip install -r requirements.txt`n" +
          "    python scripts\download_models.py")
}
$tess = @((Join-Path $env:LOCALAPPDATA 'Programs\Tesseract-OCR\tesseract.exe'),
          'C:\Program Files\Tesseract-OCR\tesseract.exe',
          'C:\Program Files (x86)\Tesseract-OCR\tesseract.exe') | Where-Object { Test-Path $_ }
if (-not $tess -and -not (Get-Command tesseract -ErrorAction SilentlyContinue) -and -not $env:IDA_TESSERACT_CMD) {
    Write-Host "[veridoc] Warning: Tesseract was not found. Scanned documents and photos will fail until it is installed (README: 'Tesseract on Windows')." -ForegroundColor Yellow
}

# ---- frontend
$npm = Get-Command npm -ErrorAction SilentlyContinue
$dist = Join-Path $Frontend 'dist\index.html'
$needBuild = $Rebuild -or -not (Test-Path $dist)
if (-not $needBuild) {
    $built = (Get-Item $dist).LastWriteTime
    $newest = Get-ChildItem -Path (Join-Path $Frontend 'src'), (Join-Path $Frontend 'index.html'), (Join-Path $Frontend 'package.json') -Recurse -File |
              Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($newest -and $newest.LastWriteTime -gt $built) { $needBuild = $true; Say "Frontend sources changed since the last build." }
}
if ($needBuild) {
    if (-not $npm) { Fail "The frontend needs a build and Node.js (npm) was not found. Install Node.js 20 or newer from https://nodejs.org" }
    Push-Location $Frontend
    try {
        if (-not (Test-Path 'node_modules')) { Say "Installing frontend packages (first run only) ..."; npm install; if ($LASTEXITCODE -ne 0) { Fail "npm install failed." } }
        Say "Building the frontend ..."
        npm run build
        if ($LASTEXITCODE -ne 0) { Fail "Frontend build failed." }
    } finally { Pop-Location }
} else {
    Say "Frontend build is up to date."
}

# ---- open the browser once the server answers (background job; the server runs in this window)
$opener = $null
if (-not $NoBrowser) {
    $opener = Start-Job -ArgumentList $Url, $Health -ScriptBlock {
        param($u, $h)
        for ($i = 0; $i -lt 240; $i++) {
            try { $r = Invoke-RestMethod -Uri $h -TimeoutSec 2; if ($r.status -eq 'ok') { Start-Process $u; return } } catch { }
            Start-Sleep -Milliseconds 500
        }
    }
}

# ---- backend (foreground: Ctrl+C stops it)
Say "Starting Veridoc at $Url  (Ctrl+C to stop). The first start loads the AI models in the background."
Push-Location $Backend
try {
    & $Python -m uvicorn app.main:app --host 127.0.0.1 --port $Port
} finally {
    Pop-Location
    if ($opener) { Stop-Job $opener -ErrorAction SilentlyContinue; Remove-Job $opener -Force -ErrorAction SilentlyContinue }
    Say "Stopped."
}
