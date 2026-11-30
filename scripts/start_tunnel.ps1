# Sehat Call - public tunnel for the Exotel phone line.
#
#   .\scripts\start_tunnel.ps1 -Check     # is the current tunnel + phone bridge working? (changes nothing)
#   .\scripts\start_tunnel.ps1            # start a NEW tunnel, update .env, restart the API,
#                                         # then print the Voicebot URL to paste into Exotel
#
# A free Cloudflare "quick tunnel" gets a new random hostname every time it starts,
# so after a restart the Exotel Voicebot URL must be updated once (the script prints it).
param([switch]$Check)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root ".env"
$python = Join-Path $root "apps\api\.venv\Scripts\python.exe"

function Read-EnvValue([string]$name) {
  $line = Get-Content $envFile | Where-Object { $_ -match "^$name=" } | Select-Object -First 1
  if ($line) { return ($line -split "=", 2)[1].Trim() } else { return "" }
}

function Set-EnvValue([string]$name, [string]$value) {
  $lines = @(Get-Content $envFile)
  if ($lines -match "^$name=") {
    $lines = $lines | ForEach-Object { if ($_ -match "^$name=") { "$name=$value" } else { $_ } }
  } else {
    $lines += "$name=$value"
  }
  [System.IO.File]::WriteAllLines($envFile, [string[]]$lines)
}

function Test-Bridge([string]$base) {
  Write-Host "Checking $base/health ..."
  try {
    $code = (Invoke-WebRequest -Uri "$base/health" -UseBasicParsing -TimeoutSec 15).StatusCode
  } catch { $code = 0 }
  if ($code -ne 200) { Write-Host "  FAIL: public URL not reachable (HTTP $code)" -ForegroundColor Red; return $false }
  Write-Host "  OK: public URL reachable" -ForegroundColor Green
  $wss = ($base -replace "^https://", "wss://") + "/telephony/exotel/media"
  if (-not (Test-Path (Join-Path $root "apps\api\scripts\smoke_exotel_wss.py"))) {
    return $true  # synthetic-call check is a local developer tool; the public URL check above is enough
  }
  Write-Host "Checking phone audio bridge (synthetic call, uses a little Sarvam TTS) ..."
  Push-Location $root
  try { & $python "apps\api\scripts\smoke_exotel_wss.py" $wss; $ok = ($LASTEXITCODE -eq 0) } finally { Pop-Location }
  if ($ok) { Write-Host "  OK: Exotel bridge answers through the tunnel" -ForegroundColor Green }
  else { Write-Host "  FAIL: bridge did not answer" -ForegroundColor Red }
  return $ok
}

$token = Read-EnvValue "EXOTEL_STREAM_TOKEN"
if (-not $token) { throw "EXOTEL_STREAM_TOKEN is empty in .env" }

if ($Check) {
  $base = Read-EnvValue "PUBLIC_BASE_URL"
  $ok = Test-Bridge $base
  Write-Host ""
  Write-Host "Exotel Voicebot URL must be exactly:" -ForegroundColor Cyan
  Write-Host (($base -replace "^https://", "wss://") + "/telephony/exotel/media/$token")
  if (-not $ok) { exit 1 } else { exit 0 }
}

# Find cloudflared (PATH or the winget install folder).
$cf = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
if (-not $cf) {
  $cf = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Recurse -Filter cloudflared.exe -ErrorAction SilentlyContinue |
    Select-Object -First 1 -ExpandProperty FullName
}
if (-not $cf) { throw "cloudflared not found. Install with: winget install Cloudflare.cloudflared" }

Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force
$log = Join-Path $env:TEMP "sehat-cloudflared.log"
Remove-Item $log -ErrorAction SilentlyContinue
Write-Host "Starting tunnel to http://localhost:8000 (keep this PC awake while testing) ..."
Start-Process -FilePath $cf -ArgumentList "tunnel", "--no-autoupdate", "--url", "http://localhost:8000" `
  -RedirectStandardError $log -WindowStyle Hidden

$base = $null
for ($i = 0; $i -lt 60 -and -not $base; $i++) {
  Start-Sleep -Seconds 1
  if (Test-Path $log) {
    $m = Select-String -Path $log -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" | Select-Object -First 1
    if ($m) { $base = $m.Matches[0].Value }
  }
}
if (-not $base) { throw "Tunnel did not report a URL. See $log" }
Write-Host "Tunnel: $base" -ForegroundColor Green

$voicebot = ($base -replace "^https://", "wss://") + "/telephony/exotel/media/$token"
Set-EnvValue "PUBLIC_BASE_URL" $base
Set-EnvValue "EXOTEL_VOICEBOT_URL" $voicebot
Write-Host "Updated .env (PUBLIC_BASE_URL, EXOTEL_VOICEBOT_URL). Restarting API ..."
Push-Location $root
try { docker compose up -d --force-recreate api | Out-Null } finally { Pop-Location }

# New quick-tunnel hostnames can take a few seconds to resolve.
for ($i = 0; $i -lt 20; $i++) {
  Start-Sleep -Seconds 3
  try { if ((Invoke-WebRequest -Uri "$base/health" -UseBasicParsing -TimeoutSec 8).StatusCode -eq 200) { break } } catch {}
}
$ok = Test-Bridge $base

Write-Host ""
Write-Host "NOW paste this into Exotel > App Bazaar > your flow > Voicebot applet > URL, then Save:" -ForegroundColor Cyan
Write-Host $voicebot
Write-Host ""
Write-Host "Tunnel keeps running in the background (process cloudflared). Log: $log"
if (-not $ok) { exit 1 }
