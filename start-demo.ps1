<#
Starts a public demo of Veridoc from this computer and keeps it reachable. Leave the window open while the demo should be up.

  1. A separate, empty backend on port 8010. It has its own data folder, so the documents in this project's storage\ folder
     (your real ones) are never used or exposed. The demo data is wiped at every start.
  2. A free tunnel (localhost.run, over SSH, no account) to that backend. Its public address is random and the service rotates
     it every so often.
  3. The interface deployed to Vercel. It reads the backend address from a small config.js at load time, so when the tunnel
     rotates this script republishes only that file (about a minute) instead of rebuilding anything. Visitors who have the page
     open during a rotation need to refresh it.

While it runs, anyone who opens the Vercel link can use the demo backend on this computer (there is no sign-in) and see what other
visitors uploaded, and every upload goes through this computer's CPU. The free tunnel is shared and slow. Stop everything with
Ctrl+C in this window or from anywhere with:   .\start-demo.ps1 -Stop

The tunnel is started without offering any of your SSH keys, and its host-key record is kept apart from your own ~/.ssh files.
One-time needs: the backend set up as in the README, Node packages installed in frontend\, `npx vercel login` done once, and the
Vercel project folder below (a static copy of the interface, linked to the Vercel project).
#>
param([switch]$Stop)
$ErrorActionPreference = 'Stop'

$root   = $PSScriptRoot
$port   = 8010
$origin = 'https://veridoc-eosin.vercel.app'                 # the Vercel address allowed to call the backend (CORS)
$ssh    = Join-Path $env:SystemRoot 'System32\OpenSSH\ssh.exe'
$hosts  = 'C:\veridoc-tunnel\known_hosts'                    # a path without spaces (it is passed to ssh on the command line)
$site   = 'C:\veridoc'                                       # static folder linked to the Vercel project
$py     = Join-Path $root 'backend\.venv\Scripts\python.exe'
$state  = Join-Path $env:LOCALAPPDATA 'Veridoc'
$data   = Join-Path $state 'demo-data'
$build  = Join-Path $state 'demo-ui-build'
$log    = Join-Path $state 'demo-tunnel.log'

function Stop-Demo {
    # Only the demo backend (found by its command line, port included), the tunnel this script started and any other copy of this
    # script are stopped, never an unrelated program. The venv's python.exe is a launcher, so the process path cannot be used.
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -match "uvicorn app\.main:app .*--port $port\b" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Get-CimInstance Win32_Process -Filter "Name='ssh.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -match 'nokey@localhost\.run' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -match 'start-demo\.ps1' -and $_.ProcessId -ne $PID } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep 1
}

function Get-TunnelUrl {
    $m = [regex]::Matches("$(Get-Content $log -Raw -ErrorAction SilentlyContinue)", 'https://[a-z0-9.-]+\.lhr\.life')
    if ($m.Count) { $m[$m.Count - 1].Value } else { $null }
}

function Test-Url($u) { try { (Invoke-RestMethod "$u/api/health" -TimeoutSec 8).status -eq 'ok' } catch { $false } }

function Start-Tunnel {
    Remove-Item $log, "$log.err" -Force -ErrorAction SilentlyContinue
    $sshArgs = @('-T', '-o', 'PubkeyAuthentication=no', '-o', 'PasswordAuthentication=no', '-o', 'BatchMode=yes',
                 '-o', 'StrictHostKeyChecking=accept-new', '-o', "UserKnownHostsFile=$hosts", '-o', 'ServerAliveInterval=30',
                 '-o', 'ExitOnForwardFailure=yes', '-R', "80:127.0.0.1:$port", 'nokey@localhost.run')
    Start-Process $ssh -ArgumentList $sshArgs -WindowStyle Hidden -RedirectStandardOutput $log -RedirectStandardError "$log.err"
    $u = $null
    for ($i = 0; $i -lt 60 -and -not $u; $i++) { Start-Sleep 1; $u = Get-TunnelUrl }
    if (-not $u) { throw ('The tunnel did not give an address. See ' + $log) }
    for ($i = 0; $i -lt 30; $i++) { if (Test-Url $u) { return $u }; Start-Sleep 2 }
    throw "The tunnel address $u does not answer. Run this script again."
}

# Publishes the backend address to the hosted interface: only config.js changes, so the upload is tiny.
function Publish-Address($u) {
    Set-Content -Path (Join-Path $site 'config.js') -Value "window.__VERIDOC_API__ = '$u/api'" -Encoding ASCII
    Push-Location $site
    try {
        npx --yes vercel@latest deploy --prod --yes | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'The Vercel deploy failed.' }
    } finally { Pop-Location }
}

if ($Stop) { Stop-Demo; Write-Host 'Demo stopped. The Vercel page now shows that the server cannot be reached.'; return }

foreach ($need in @($ssh, $py, (Join-Path $site 'vercel.json'), (Split-Path $hosts))) {
    if (-not (Test-Path $need)) { throw "Missing: $need" }
}

Stop-Demo
New-Item -ItemType Directory -Force $state | Out-Null
if ($data -like '*\Veridoc\demo-data' -and (Test-Path $data)) { Remove-Item -Recurse -Force $data }

Write-Host '1/4 Starting the demo backend (empty data folder)...'
$env:IDA_DATA_DIR = $data
$env:IDA_CORS_ORIGINS = "[`"$origin`"]"
$env:IDA_MAX_UPLOAD_MB = '15'
Start-Process $py -ArgumentList "-W ignore -m uvicorn app.main:app --host 127.0.0.1 --port $port" `
    -WorkingDirectory (Join-Path $root 'backend') -WindowStyle Hidden
$up = $false
for ($i = 0; $i -lt 90 -and -not $up; $i++) {
    try { $up = (Invoke-RestMethod "http://127.0.0.1:$port/api/health" -TimeoutSec 2).status -eq 'ok' } catch { Start-Sleep 1 }
}
if (-not $up) { Stop-Demo; throw 'The demo backend did not start.' }

Write-Host '2/4 Opening the tunnel...'
$url = Start-Tunnel

Write-Host '3/4 Building the interface...'
Push-Location (Join-Path $root 'frontend')
try {
    npm run build -- --outDir $build --emptyOutDir
    if ($LASTEXITCODE -ne 0) { throw 'The interface build failed.' }
} finally { Pop-Location }
if (Test-Path (Join-Path $site 'assets')) { Remove-Item -Recurse -Force (Join-Path $site 'assets') }
Copy-Item (Join-Path $build '*') $site -Recurse -Force

Write-Host '4/4 Deploying to Vercel (about a minute)...'
Publish-Address $url
$published = $url

Write-Host ''
Write-Host "Demo link:   $origin"
Write-Host "Tunnel:      $url"
Write-Host 'Keeping the address up to date. Leave this window open. Stop: Ctrl+C here, or  .\start-demo.ps1 -Stop'

while ($true) {
    Start-Sleep 20
    try {
        if (-not (Test-Url "http://127.0.0.1:$port")) { Write-Host 'The demo backend stopped; ending.'; break }
        $running = @(Get-CimInstance Win32_Process -Filter "Name='ssh.exe'" | Where-Object { $_.CommandLine -match 'nokey@localhost\.run' }).Count
        $latest = if ($running) { Get-TunnelUrl } else { Write-Host 'The tunnel dropped; reopening it...'; Start-Tunnel }
        if ($latest -and $latest -ne $published -and (Test-Url $latest)) {
            Write-Host ("{0:HH:mm:ss}  New tunnel address {1}; republishing..." -f (Get-Date), $latest)
            Publish-Address $latest
            $published = $latest
            Write-Host ("{0:HH:mm:ss}  Done." -f (Get-Date))
        }
    } catch { Write-Host ("{0:HH:mm:ss}  {1} (will retry)" -f (Get-Date), $_.Exception.Message) }
}
Stop-Demo
