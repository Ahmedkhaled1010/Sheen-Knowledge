<#
.SYNOPSIS
  One-time setup for the code-review step (Open Code Review, delegation mode).

.DESCRIPTION
  Checks prerequisites, installs what is missing, and installs the step.
  Safe to re-run: anything already installed is skipped.

  Installs on this machine:
    - ocr CLI (npm global): @alibaba-group/open-code-review
    - Claude Code plugin:   open-code-review@open-code-review
    - Spec Kit step:        code-review (from steps\code-review)

  Does NOT install Node.js, git, Claude Code or Spec Kit (specify); it
  tells you what to install if they are missing.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\setup-code-review.ps1
#>
[CmdletBinding()]
param(
    [switch]$Force   # reinstall the step even if already installed
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$failed = $false

function Write-Ok($msg)   { Write-Host "[ok]   $msg" -ForegroundColor Green }
function Write-Do($msg)   { Write-Host "[run]  $msg" -ForegroundColor Cyan }
function Write-Miss($msg) { Write-Host "[MISS] $msg" -ForegroundColor Red; $script:failed = $true }

function Test-Cmd($name) { [bool](Get-Command $name -ErrorAction SilentlyContinue) }

# Run a native command; return $true on exit code 0 (no exception on failure).
function Invoke-Native {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    return ($LASTEXITCODE -eq 0)
}

# Run a native command and capture stdout+stderr as text plus its exit code. Never throws on
# stderr output (Windows PowerShell 5.1 turns redirected stderr into errors under -ErrorAction Stop).
function Invoke-Capture([string]$Exe, [string[]]$Arguments) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { $out = & $Exe @Arguments 2>&1 | ForEach-Object { "$_" } } finally { $ErrorActionPreference = $old }
    [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = (@($out) -join "`n") }
}

Write-Host "== Prerequisites =="

# git >= 2.41
if (Test-Cmd git) {
    $gitText = (git --version) -join ' '
    if ($gitText -match '(\d+)\.(\d+)') {
        $ver = [version]"$($Matches[1]).$($Matches[2])"
        if ($ver -ge [version]'2.41') { Write-Ok "git $ver" }
        else { Write-Miss "git $ver found, 2.41 or later is required. Update git." }
    } else { Write-Miss "Could not read git version: $gitText" }
} else { Write-Miss "git not found. Install git 2.41 or later." }

if (Test-Cmd node) { Write-Ok "node $((node --version))" }
else { Write-Miss "node not found. Install Node.js (needed for npm)." }

if (Test-Cmd npm) { Write-Ok "npm" } else { Write-Miss "npm not found. Install Node.js." }

if (Test-Cmd claude) { Write-Ok "claude CLI" }
else { Write-Miss "claude CLI not found. Install Claude Code and sign in with your own account." }

if (Test-Cmd specify) { Write-Ok "specify (Spec Kit)" }
else { Write-Miss "specify not found. Install Spec Kit (the 'specify' CLI)." }

if ($failed) {
    Write-Host "`nFix the missing items above, then run this script again." -ForegroundColor Yellow
    exit 1
}

Write-Host "`n== ocr CLI =="
if (Test-Cmd ocr) {
    Write-Ok "ocr already installed"
} else {
    Write-Do "npm install -g @alibaba-group/open-code-review"
    if (-not (Invoke-Native npm @('install', '-g', '@alibaba-group/open-code-review'))) {
        Write-Miss "npm install failed."
    } elseif (-not (Test-Cmd ocr)) {
        Write-Miss "ocr installed but not on PATH. Open a new terminal and re-run this script."
    } else { Write-Ok "ocr installed" }
}

Write-Host "`n== Claude Code plugin =="
$pluginId = 'open-code-review@open-code-review'
$pluginList = (Invoke-Capture 'claude' @('plugin', 'list')).Output
if ($pluginList -match [regex]::Escape($pluginId)) {
    Write-Ok "$pluginId already installed"
} else {
    Write-Do "claude plugin marketplace add alibaba/open-code-review"
    [void](Invoke-Native claude @('plugin', 'marketplace', 'add', 'alibaba/open-code-review'))
    Write-Do "claude plugin install $pluginId"
    if (Invoke-Native claude @('plugin', 'install', $pluginId)) { Write-Ok "$pluginId installed" }
    else { Write-Miss "Plugin install failed. In Claude Code run: /plugin marketplace add alibaba/open-code-review, then /plugin install $pluginId" }
}

Write-Host "`n== Spec Kit step =="
Push-Location $repoRoot
try {
    $stepList = (Invoke-Capture 'specify' @('workflow', 'step', 'list')).Output
    if (($stepList -match 'code-review') -and -not $Force) {
        Write-Ok "code-review step already installed (use -Force to reinstall)"
    } else {
        $stepArgs = @('workflow', 'step', 'add', 'code-review', '--dev', 'steps\code-review')
        if ($Force -or ($stepList -match 'code-review')) { $stepArgs += '--force' }
        Write-Do "specify $($stepArgs -join ' ')"
        if (Invoke-Native specify $stepArgs) { Write-Ok "code-review step installed" }
        else { Write-Miss "Step install failed." }
    }
} finally { Pop-Location }

Write-Host ""
if ($failed) {
    Write-Host "Setup finished with problems. See [MISS] lines above." -ForegroundColor Yellow
    exit 1
}
Write-Host "Setup complete. Check with: specify workflow step list" -ForegroundColor Green
Write-Host "Note: review diffs are sent to Anthropic through your own Claude account."
