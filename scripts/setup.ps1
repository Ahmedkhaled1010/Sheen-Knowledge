<#
.SYNOPSIS
  One-command setup for the Sheen Knowledge bundle (code-review, security-review, secrets-scan, env-check steps).

.DESCRIPTION
  Safe to re-run: anything already done is skipped.

  1. Prerequisites: git 2.41+, Node.js, Python 3.10+. Missing ones can be
     installed with winget (asks first, or use -Yes). Also checks `claude`
     and `specify`, which this script does not install.
  2. code-review: ocr CLI, Claude Code plugin, step (scripts\setup-code-review.ps1).
  3. security-review: pip 'cryptography', verifies the package against its
     SHA-256 manifest and writes its config (tools\security-review\install.py).
  4. Signed vulnerability database, per member: creates YOUR signing key
     (you choose the passphrase) and downloads/signs the OSV data
     (NuGet + npm, a few hundred MB, internet needed). Skip with -SkipDatabase.
  5. Installs the security-review, secrets-scan and env-check steps.

  Never stored: your passphrase. It is held in memory for this run only.
  Keep tools\security-review\data\ private (git-ignored): it holds your signing key.

.PARAMETER Yes            Do not ask before installing prerequisites or downloading the database.
.PARAMETER SkipDatabase   Skip step 4 (dependency scan will report NOT_ASSESSED until done).
.PARAMETER UpdateDatabase Only refresh the vulnerability database (asks for your passphrase).
.PARAMETER Force          Reinstall the workflow steps.
.PARAMETER SkipLaya       Skip the Laya server install used by the `decision` step.
.PARAMETER LayaHome       Where Laya is installed (default: %USERPROFILE%\laya). Outside the repo.
                          Start it with scripts\start-laya.ps1 (same -LayaHome if you changed it).
.PARAMETER UseBundle      Also register the Sheen step catalog and run `specify bundle install` for
                          bundles\sheen-knowledge. UNVERIFIED against a real Spec Kit install; bundle
                          install is not transactional. The --dev installs below still run afterwards
                          as the fallback, so steps end up installed either way.
.PARAMETER StepCatalogUrl HTTPS URL of catalog\steps.json (only used with -UseBundle).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
#>
[CmdletBinding()]
param(
    [switch]$Yes,
    [switch]$SkipDatabase,
    [switch]$UpdateDatabase,
    [switch]$Force,
    [switch]$UseBundle,
    [switch]$SkipLaya,
    [string]$LayaHome = (Join-Path $HOME 'laya'),
    [string]$StepCatalogUrl = 'https://raw.githubusercontent.com/Ahmedkhaled1010/Sheen-Knowledge/master/catalog/steps.json'
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$pkg      = Join-Path $repoRoot 'tools\security-review'
$data     = Join-Path $pkg 'data'
$problems = New-Object System.Collections.Generic.List[string]

function Write-Ok($m)   { Write-Host "[ok]   $m" -ForegroundColor Green }
function Write-Do($m)   { Write-Host "[run]  $m" -ForegroundColor Cyan }
function Write-Warn2($m){ Write-Host "[warn] $m" -ForegroundColor Yellow }
function Write-Bad($m)  { Write-Host "[MISS] $m" -ForegroundColor Red; $script:problems.Add($m) }
function Test-Cmd($n)   { [bool](Get-Command $n -ErrorAction SilentlyContinue) }

# Run a native command and capture stdout+stderr as text plus its exit code. Never throws on
# stderr output (Windows PowerShell 5.1 turns redirected stderr into errors under -ErrorAction Stop).
function Invoke-Capture([string]$Exe, [string[]]$Arguments) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { $out = & $Exe @Arguments 2>&1 | ForEach-Object { "$_" } } finally { $ErrorActionPreference = $old }
    [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = (@($out) -join "`n") }
}

# Write text as UTF-8 WITHOUT a byte-order mark. Windows PowerShell 5.1 `Set-Content -Encoding utf8`
# adds a BOM, which Python's JSON reader rejects ("Unexpected UTF-8 BOM").
function Write-Utf8NoBom {
    param([Parameter(Mandatory, Position = 0)][string]$Path, [Parameter(ValueFromPipeline)]$InputObject)
    begin { $lines = New-Object System.Collections.Generic.List[string] }
    process { $lines.Add([string]$InputObject) }
    end { [IO.File]::WriteAllText($Path, (($lines -join "`n") + "`n"), (New-Object Text.UTF8Encoding($false))) }
}

function Update-SessionPath {
    $m = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $u = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = (($m, $u) | Where-Object { $_ }) -join ';'
}

function Confirm-Step($question) {
    if ($Yes) { return $true }
    $a = Read-Host "$question [y/N]"
    return ($a -match '^(y|yes)$')
}

# Returns the first working python (python or py -3), or $null.
function Get-Python {
    foreach ($c in @('python', 'python3')) {
        $cmd = Get-Command $c -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source -notmatch 'WindowsApps') {
            $r = Invoke-Capture $cmd.Source @('-c', 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)')
            if ($r.ExitCode -eq 0) { return $cmd.Source }
        }
    }
    return $null
}

function Install-WithWinget($id, $label) {
    if (-not (Test-Cmd winget)) { Write-Bad "$label missing and winget is not available. Install $label manually."; return }
    if (-not (Confirm-Step "Install $label with winget?")) { Write-Bad "$label missing (install skipped)."; return }
    Write-Do "winget install --id $id -e"
    & winget install --id $id -e --accept-package-agreements --accept-source-agreements
    Update-SessionPath
}

# ---------------------------------------------------------------- database only
function Update-Database {
    $py = Get-Python
    if (-not $py) { throw "Python 3.10+ not found. Run scripts\setup.ps1 without -UpdateDatabase first." }
    $hubJson = Join-Path $data 'hub.json'
    if (-not (Test-Path $hubJson)) { throw "No database config at $hubJson. Run scripts\setup.ps1 first." }
    $secure = Read-Host "Choose/enter your signing-key passphrase" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try {
        $env:SNAPDIST_KEY_PASSPHRASE = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
        Push-Location (Join-Path $pkg 'vendor\cve-engine')
        try {
            Write-Do "snapdist hub-update (downloads OSV data; this can take a while)"
            & $py -B -E -s -m snapdist hub-update --config $hubJson
            if ($LASTEXITCODE -ne 0) { throw "hub-update failed (exit $LASTEXITCODE)." }
        } finally { Pop-Location }
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        Remove-Item Env:SNAPDIST_KEY_PASSPHRASE -ErrorAction SilentlyContinue
    }
    Write-Ok "database updated"
}

if ($UpdateDatabase) { Update-Database; exit 0 }

# ---------------------------------------------------------------- 1. prerequisites
Write-Host "== 1. Prerequisites =="
Update-SessionPath

if (-not (Test-Cmd git)) { Install-WithWinget 'Git.Git' 'git' }
if (Test-Cmd git) {
    if ((git --version) -match '(\d+)\.(\d+)') {
        $v = [version]"$($Matches[1]).$($Matches[2])"
        if ($v -ge [version]'2.41') { Write-Ok "git $v" } else { Write-Bad "git $v found, 2.41+ required. Update git." }
    }
}

if (-not (Test-Cmd node)) { Install-WithWinget 'OpenJS.NodeJS.LTS' 'Node.js' }
if (Test-Cmd node) { Write-Ok "node $((node --version))" }

$py = Get-Python
if (-not $py) { Install-WithWinget 'Python.Python.3.13' 'Python 3.13'; $py = Get-Python }
if ($py) { Write-Ok "python: $py" } else { Write-Bad "Python 3.10+ not found (a Windows Store shortcut does not count)." }

if (Test-Cmd claude) { Write-Ok "claude CLI" } else { Write-Bad "claude CLI not found. Install Claude Code and sign in with your own account." }
if (Test-Cmd specify) { Write-Ok "specify (Spec Kit)" } else { Write-Bad "specify not found. Install Spec Kit (the 'specify' CLI) as your team does." }

if ($problems.Count -gt 0) {
    Write-Host "`nFix the items above (open a NEW terminal if something was just installed), then run this script again." -ForegroundColor Yellow
    exit 1
}

# ---------------------------------------------------------------- 1b. Spec Kit bundle (optional)
if ($UseBundle) {
    Write-Host "`n== 1b. Spec Kit bundle (-UseBundle) =="
    $bundleDir = Join-Path $repoRoot 'bundles\sheen-knowledge'
    Push-Location $repoRoot
    try {
        # NOTE: per the Spec Kit docs a project-level step-catalogs.yml replaces the default step
        # catalogs rather than adding to them. Check `specify workflow step catalog list` afterwards.
        Write-Do "specify workflow step catalog add $StepCatalogUrl --name sheen"
        & specify workflow step catalog add $StepCatalogUrl --name sheen
        if ($LASTEXITCODE -ne 0) { Write-Warn2 "Could not add the step catalog (it may already exist)." }

        Write-Do "specify bundle validate --path bundles\sheen-knowledge"
        & specify bundle validate --path $bundleDir
        if ($LASTEXITCODE -ne 0) { Write-Warn2 "Bundle validation reported problems (see above)." }

        Write-Do "specify bundle install bundles\sheen-knowledge"
        & specify bundle install $bundleDir
        if ($LASTEXITCODE -ne 0) { Write-Warn2 "Bundle install reported problems; continuing with the --dev fallback below." }
        else { Write-Ok "bundle installed" }
    } finally { Pop-Location }
}

# ---------------------------------------------------------------- 2. code-review
Write-Host "`n== 2. code-review step =="
$cr = Join-Path $PSScriptRoot 'setup-code-review.ps1'
if ($Force) { & $cr -Force } else { & $cr }
if ($LASTEXITCODE -ne 0) { $problems.Add('code-review setup reported problems (see above).') }

# ---------------------------------------------------------------- 3. security-review package
Write-Host "`n== 3. security-review package =="
if (-not (Test-Path (Join-Path $pkg 'install.py'))) {
    Write-Bad "Package not found at $pkg."
} else {
    if ((Invoke-Capture $py @('-c', 'import cryptography')).ExitCode -ne 0) {
        Write-Do "python -m pip install cryptography"
        & $py -m pip install cryptography
        if ($LASTEXITCODE -ne 0) { Write-Bad "pip install cryptography failed." }
    } else { Write-Ok "cryptography" }

    Push-Location $pkg
    try {
        Write-Do "python install.py (verifies SHA-256 manifest, writes config)"
        & $py install.py
        if ($LASTEXITCODE -ne 0) { Write-Bad "install.py failed. If it reports hash mismatches, re-clone the repo (line-ending or file changes)." }
        else { Write-Ok "package verified and configured" }
    } finally { Pop-Location }
}

# ---------------------------------------------------------------- 4. signed database
Write-Host "`n== 4. Signed vulnerability database (yours, per member) =="
$storeCfg = Join-Path $pkg 'config\snapshot-store.json'
$storeDir = Join-Path $data 'store'
if ($SkipDatabase) {
    Write-Warn2 "Skipped. Dependency scan reports NOT_ASSESSED until you run: scripts\setup.ps1 (without -SkipDatabase)."
} elseif ($problems.Count -gt 0) {
    Write-Warn2 "Skipped because of earlier problems."
} elseif ((Test-Path $storeCfg) -and (Test-Path $storeDir)) {
    Write-Ok "database store already set up (refresh it with: scripts\setup.ps1 -UpdateDatabase)"
} elseif (-not (Confirm-Step "Create your signing key and download the vulnerability database now (internet, a few hundred MB)?")) {
    Write-Warn2 "Skipped. Re-run scripts\setup.ps1 later to create it."
} else {
    New-Item -ItemType Directory -Force $data | Out-Null
    $pem   = Join-Path $data 'hub.pem'
    $trust = Join-Path $data 'trust.json'
    $hub   = Join-Path $data 'hub.json'
    $secure = Read-Host "Choose a passphrase for YOUR signing key (remember it; it is not stored)" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try {
        $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
        if ([string]::IsNullOrEmpty($plain)) { throw "Passphrase cannot be empty." }
        $env:SNAPDIST_KEY_PASSPHRASE = $plain
        Push-Location (Join-Path $pkg 'vendor\cve-engine')
        try {
            if (-not (Test-Path $pem)) {
                Write-Do "snapdist keygen"
                & $py -B -E -s -m snapdist keygen --key-out $pem --trust-out $trust
                if ($LASTEXITCODE -ne 0) { throw "keygen failed (exit $LASTEXITCODE)." }
            } else { Write-Ok "signing key already exists" }

            @{
                root         = $storeDir
                trust        = $trust
                key_provider = @{ provider = 'passphrase-file'; path = $pem }
                hub_id       = "local-$($env:COMPUTERNAME.ToLower())"
                ecosystems   = @('NuGet', 'npm')
            } | ConvertTo-Json -Depth 5 | Write-Utf8NoBom $hub

            Write-Do "snapdist hub-update (downloads OSV data; this can take a while)"
            & $py -B -E -s -m snapdist hub-update --config $hub
            if ($LASTEXITCODE -ne 0) { throw "hub-update failed (exit $LASTEXITCODE)." }
        } finally { Pop-Location }

        @{ root = $storeDir; trust = $trust } | ConvertTo-Json | Write-Utf8NoBom $storeCfg
        Write-Ok "signed database store created"
    } catch {
        Write-Bad "Database setup failed: $($_.Exception.Message)"
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        Remove-Item Env:SNAPDIST_KEY_PASSPHRASE -ErrorAction SilentlyContinue
    }
}

# ---------------------------------------------------------------- 4b. Laya server (decision step)
Write-Host "`n== 4b. Laya server for the decision step =="
$layaExe = Join-Path $LayaHome '.venv\Scripts\laya-serve.exe'
if (-not $SkipLaya -and -not (Test-Path $layaExe)) {
    Write-Host ""
    Write-Host "  Laya requirements (check before you continue):" -ForegroundColor Yellow
    Write-Host "   - Disk:   about 3 GB free on the install drive ($((Split-Path -Qualifier $LayaHome))). Use -LayaHome <folder> to pick another drive."
    Write-Host "   - Memory: about 8 GB of FREE RAM + virtual memory when you start it. Close Chrome, Discord and other heavy apps."
    Write-Host "   - Windows 'paging file too small' (error 1455): free space on C: or raise the paging file (Settings > System > About >"
    Write-Host "     Advanced system settings > Performance > Advanced > Virtual memory)."
    Write-Host "   - Internet: about 1.5 GB for the install, plus about 0.8 GB for the model on first start."
    Write-Host "   - Not needed unless you use the 'decision' step. Skip with -SkipLaya."
    Write-Host ""
}
if ($SkipLaya) {
    Write-Warn2 "Skipped. The decision step needs a Laya server (see .specify\decision\README.md)."
} elseif (Test-Path $layaExe) {
    Write-Ok "Laya already installed at $LayaHome (start it with scripts\start-laya.ps1)"
} elseif (-not (Confirm-Step "Install Laya locally in $LayaHome (downloads about 1-1.5 GB now, plus about 0.8 GB of models on first start)?")) {
    Write-Warn2 "Skipped. Re-run scripts\setup.ps1 later to install it."
} else {
    if (-not (Test-Cmd uv)) { Install-WithWinget 'astral-sh.uv' 'uv' }
    if (-not (Test-Cmd uv)) {
        Write-Bad "uv not found; cannot install Laya. Install uv (https://docs.astral.sh/uv/) and re-run."
    } else {
        try {
            New-Item -ItemType Directory -Force $LayaHome | Out-Null
            $venv = Join-Path $LayaHome '.venv'
            Write-Do "uv venv $venv --python 3.12"
            & uv venv $venv --python 3.12
            if ($LASTEXITCODE -ne 0) { throw "uv venv failed (exit $LASTEXITCODE)." }
            Write-Do "uv pip install laya[serve]==0.5.13 (CPU Torch; large download)"
            & uv pip install --python (Join-Path $venv 'Scripts\python.exe') 'laya[serve]==0.5.13' --torch-backend=cpu
            if ($LASTEXITCODE -ne 0) { throw "uv pip install failed (exit $LASTEXITCODE)." }
            if (-not (Test-Path $layaExe)) { throw "laya-serve.exe not found after install." }
            Write-Ok "Laya installed. Start it in its own window: scripts\start-laya.ps1"
        } catch { Write-Bad "Laya install failed: $($_.Exception.Message)" }
    }
}

# ---------------------------------------------------------------- 5. step install
Write-Host "`n== 5. Workflow steps (security-review, secrets-scan, env-check) =="
Push-Location $repoRoot
try {
    $stepList = (Invoke-Capture 'specify' @('workflow', 'step', 'list')).Output
    foreach ($name in @('security-review', 'secrets-scan', 'env-check')) {
        $has = $stepList -match "(?<![\w-])$([regex]::Escape($name))(?![\w-])"
        if ($has -and -not $Force) { Write-Ok "$name step already installed"; continue }
        $a = @('workflow', 'step', 'add', $name, '--dev', "steps\$name")
        if ($has) { $a += '--force' }
        Write-Do "specify $($a -join ' ')"
        & specify @a
        if ($LASTEXITCODE -eq 0) { Write-Ok "$name step installed" } else { Write-Bad "$name step install failed." }
    }
} finally { Pop-Location }

# ---------------------------------------------------------------- 6. final check
Write-Host "`n== 6. Final check =="
if ($py) {
    Push-Location $pkg
    try {
        & $py -B -I tools\sr.py preflight --root $repoRoot
    } finally { Pop-Location }
}
Write-Host ""
if ($problems.Count -gt 0) {
    Write-Host "Setup finished with problems:" -ForegroundColor Yellow
    $problems | ForEach-Object { Write-Host " - $_" -ForegroundColor Yellow }
    exit 1
}
Write-Host "Setup complete." -ForegroundColor Green
Write-Host "  specify workflow step list     # code-review and security-review must appear"
Write-Host "  Refresh the vulnerability database any time: scripts\setup.ps1 -UpdateDatabase"
Write-Host "Privacy: review content is sent to Anthropic through your own Claude account (code-review, and security-review with source_review: true)."
