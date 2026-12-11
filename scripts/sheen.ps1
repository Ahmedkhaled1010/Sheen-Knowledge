<#
.SYNOPSIS
  Start the Sheen UI, or run one of its commands, from a normal PowerShell window.

.DESCRIPTION
  The Sheen UI shows the workflows of your role bundle, checks what each one needs on this computer, installs ONLY what is
  missing (after you confirm), asks for the inputs, and runs the workflow. This script just finds a suitable Python and starts it.
  It installs nothing itself and needs no administrator rights.

  With no arguments it opens the UI for the current folder:
      powershell -ExecutionPolicy Bypass -File scripts\sheen.ps1

  Other commands (all read-only unless noted):
      sheen.ps1 list                                   bundles and workflows
      sheen.ps1 doctor                                 what is installed on this computer
      sheen.ps1 plan --workflow code-review            what that workflow needs and what is missing
      sheen.ps1 install --workflow code-review         installs what is missing, asking first (add --dry-run to only see it)
      sheen.ps1 serve --project C:\work\my-project     the UI for another folder (add --no-open to not open the browser)
      sheen.ps1 check                                  consistency of the registry (for people who add workflows)

  Environment variable SHEEN_PYTHON: full path of the Python to use, instead of the automatic search.
#>
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$pkg = Join-Path $repo 'tools\sheen-ui'

function Test-HasYaml([string]$python) {
    # a Python that can import what the UI needs; the Microsoft Store "python.exe" shim is not one
    if (-not $python -or -not (Test-Path -LiteralPath $python)) { return $false }
    if ($python -like '*\WindowsApps\*') { return $false }
    try { & $python -c "import yaml" 2>$null; return ($LASTEXITCODE -eq 0) } catch { return $false }
}

function Find-SheenPython {
    if ($env:SHEEN_PYTHON) {
        if (Test-HasYaml $env:SHEEN_PYTHON) { return $env:SHEEN_PYTHON }
        throw "SHEEN_PYTHON is set to '$($env:SHEEN_PYTHON)', but that is not a Python that has PyYAML. Unset it or point it to another Python."
    }
    $candidates = @()
    # 1. Spec Kit's own Python (installed with `uv tool install specify-cli`): it always has PyYAML
    $uv = Get-Command uv -ErrorAction SilentlyContinue
    if ($uv) {
        try { $dir = (& $uv.Source tool dir 2>$null | Select-Object -First 1); if ($dir) { $candidates += (Join-Path $dir 'specify-cli\Scripts\python.exe') } } catch { }
    }
    if ($env:APPDATA) { $candidates += (Join-Path $env:APPDATA 'uv\tools\specify-cli\Scripts\python.exe') }
    $specify = Get-Command specify -ErrorAction SilentlyContinue
    if ($specify) { $candidates += (Join-Path (Split-Path $specify.Source) 'python.exe') }
    # 2. any other Python on PATH that happens to have PyYAML
    foreach ($name in 'python', 'python3', 'py') {
        foreach ($c in (Get-Command $name -All -ErrorAction SilentlyContinue)) { $candidates += $c.Source }
    }
    foreach ($c in $candidates) { if (Test-HasYaml $c) { return $c } }
    return $null
}

try {
    $python = Find-SheenPython
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 2
}
if (-not $python) {
    Write-Host ''
    Write-Host 'The Sheen UI needs Python with PyYAML, and none was found on this computer.' -ForegroundColor Yellow
    Write-Host ''
    Write-Host 'The simplest way to get one is to install Spec Kit, which brings its own Python:'
    Write-Host '  1. Install uv:        winget install --id astral-sh.uv -e --scope user'
    Write-Host '  2. Install Spec Kit:  uv tool install specify-cli --from git+https://github.com/github/spec-kit.git'
    Write-Host '  3. Open a NEW PowerShell window and run this script again.'
    Write-Host ''
    Write-Host 'Or run the older all-in-one setup: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1'
    Write-Host 'Nothing was installed or changed.'
    exit 2
}

$argsList = @($args)
if ($argsList.Count -eq 0) { $argsList = @('serve', '--project', (Get-Location).Path) }
elseif ($argsList[0] -in @('-h', '-?', '--help', '/?', 'help')) { Get-Help $MyInvocation.MyCommand.Path -Full | Out-String | Write-Host; exit 0 }

$env:PYTHONPATH = $pkg + $(if ($env:PYTHONPATH) { ';' + $env:PYTHONPATH } else { '' })
$env:PYTHONUTF8 = '1'
& $python -B -m sheen_ui @argsList
exit $LASTEXITCODE
