<#
.SYNOPSIS
  Generates catalog\steps.json: a Spec Kit workflow-step catalog for the steps in steps\.

.DESCRIPTION
  For each step folder that has a non-empty step.yml and __init__.py, records
  the version, the raw download URLs and a SHA-256 for each file. Empty
  placeholder steps are skipped.

  Because every file is pinned by SHA-256, re-run this script after ANY change
  to a step, commit the new catalog\steps.json, and bump the step version in
  its step.yml. Otherwise installs from the catalog fail the hash check.

  Publishing is a separate, deliberate action: this script only writes the file.

.PARAMETER Ref   Git ref used in the download URLs (default: master). A release tag is safer than a branch.
.PARAMETER Repo  GitHub "owner/name" (default: derived from the origin remote).
#>
[CmdletBinding()]
param(
    [string]$Ref = 'master',
    [string]$Repo
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot

if (-not $Repo) {
    $remote = (git -C $repoRoot remote get-url origin) -join ''
    if ($remote -match 'github\.com[:/]([^/]+/[^/.]+?)(\.git)?$') { $Repo = $Matches[1] }
    else { throw "Could not derive owner/name from remote '$remote'. Pass -Repo owner/name." }
}
$base = "https://raw.githubusercontent.com/$Repo/$Ref"

# Hash LF-normalized bytes: that is what GitHub serves (see .gitattributes).
function Get-Sha($path) {
    $bytes = [IO.File]::ReadAllBytes($path)
    $lf = New-Object System.Collections.Generic.List[byte]
    for ($i = 0; $i -lt $bytes.Length; $i++) {
        if (-not ($bytes[$i] -eq 13 -and ($i + 1) -lt $bytes.Length -and $bytes[$i + 1] -eq 10)) { $lf.Add($bytes[$i]) }
    }
    $sha = [Security.Cryptography.SHA256]::Create()
    ([BitConverter]::ToString($sha.ComputeHash($lf.ToArray())) -replace '-', '').ToLower()
}

$steps = [ordered]@{}
foreach ($dir in Get-ChildItem (Join-Path $repoRoot 'steps') -Directory | Sort-Object Name) {
    $yml  = Join-Path $dir.FullName 'step.yml'
    $init = Join-Path $dir.FullName '__init__.py'
    if (-not ((Test-Path $yml) -and (Test-Path $init)) -or (Get-Item $yml).Length -eq 0 -or (Get-Item $init).Length -eq 0) {
        Write-Host "[skip] $($dir.Name): empty or incomplete placeholder"
        continue
    }
    $version = $null
    foreach ($line in Get-Content $yml) { if ($line -match '^\s+version:\s*"?([0-9][^"\s]*)"?\s*$') { $version = $Matches[1]; break } }
    if (-not $version) { throw "No version found in $yml" }

    $steps[$dir.Name] = [ordered]@{
        version      = $version
        step_yml_url = "$base/steps/$($dir.Name)/step.yml"
        init_url     = "$base/steps/$($dir.Name)/__init__.py"
        sha256       = [ordered]@{
            'step.yml'    = Get-Sha $yml
            '__init__.py' = Get-Sha $init
        }
    }
    Write-Host "[ok]   $($dir.Name) $version"
}

$catalogDir = Join-Path $repoRoot 'catalog'
New-Item -ItemType Directory -Force $catalogDir | Out-Null
$out = Join-Path $catalogDir 'steps.json'
# UTF-8 without a byte-order mark (Windows PowerShell 5.1 Set-Content -Encoding utf8 adds one).
$json = [ordered]@{ schema_version = '1.0'; steps = $steps } | ConvertTo-Json -Depth 6
[IO.File]::WriteAllText($out, $json + "`n", (New-Object Text.UTF8Encoding($false)))
Write-Host "`nWrote $out"
Write-Host "Catalog URL once pushed: $base/catalog/steps.json"
