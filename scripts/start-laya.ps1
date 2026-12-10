<#
.SYNOPSIS
  Starts the local Laya server used by the `decision` step (http://127.0.0.1:8000).

.DESCRIPTION
  Run in its own PowerShell window and keep it open while workflows use `decision`.
  The first start downloads the model (about 0.8 GB) and needs internet; use -Offline
  afterwards. Do not set LAYA_JEV_STRICT: it removes the usage.truncated field the
  step uses to warn about cut input.

  Install first with scripts\setup.ps1. Match the port with .specify\decision\config.yml
  (or your .specify\decision\local.yml).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\start-laya.ps1
#>
[CmdletBinding()]
param(
    [string]$LayaHome = (Join-Path $HOME 'laya'),
    [int]$Port = 8000,
    [switch]$Offline
)

$ErrorActionPreference = 'Stop'
$exe = Join-Path $LayaHome '.venv\Scripts\laya-serve.exe'
if (-not (Test-Path $exe)) {
    Write-Host "Laya is not installed at $LayaHome. Run scripts\setup.ps1 first (or pass -LayaHome)." -ForegroundColor Red
    exit 1
}

try {
    Invoke-RestMethod "http://127.0.0.1:$Port/health" -TimeoutSec 3 | Out-Null
    Write-Host "Something already answers on port $Port. Laya may already be running." -ForegroundColor Yellow
    exit 0
} catch { }

$env:LAYA_HOST          = '127.0.0.1'
$env:LAYA_PORT          = "$Port"
$env:LAYA_MODELS        = 'english'
$env:LAYA_DEFAULT_MODEL = 'english'
$env:HF_HOME            = Join-Path $LayaHome 'hf-cache'
Remove-Item Env:LAYA_JEV_STRICT -ErrorAction SilentlyContinue
if ($Offline) { $env:HF_HUB_OFFLINE = '1' }

Write-Host "Starting Laya on http://127.0.0.1:$Port (Ctrl+C to stop). First start downloads the model."
& $exe
