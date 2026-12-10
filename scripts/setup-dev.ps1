<#
.SYNOPSIS
  Installs the developer toolchains used by the sheen-dev bundle (.NET, Java, Maven, Gradle, Node, Chrome).

.DESCRIPTION
  Safe to re-run: anything already installed is skipped. Asks before every install (use -Yes to skip
  the questions). Run scripts\setup.ps1 first for the Sheen tooling itself.

  Installed with winget:   .NET SDK 8, Eclipse Temurin JDK 21, Node.js LTS, Google Chrome (Angular Karma tests)
  Downloaded and verified: Gradle (latest, SHA-256 from gradle.org) and Maven 3.9.9 (SHA-512 from apache.org),
                           unpacked to %USERPROFILE%\tools. You are asked before your user PATH is changed.

  Projects that ship a wrapper (mvnw, gradlew) do not need the global Maven or Gradle at all, and the
  build-test step prefers the wrapper. Angular projects use their own local CLI (npx ng), so no global
  Angular CLI is installed.

.PARAMETER Stacks         Any of dotnet, java, angular (default: all three). Example: -Stacks java,angular
.PARAMETER Yes            Do not ask before installing.
.PARAMETER SkipMavenGradle Do not download Maven and Gradle.
.PARAMETER ToolsHome      Where Maven and Gradle are unpacked (default: %USERPROFILE%\tools).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\setup-dev.ps1 -Stacks java,angular
#>
[CmdletBinding()]
param(
    [string[]]$Stacks = @('dotnet', 'java', 'angular'),   # e.g. -Stacks java,angular
    [switch]$Yes,
    [switch]$SkipMavenGradle,
    [string]$ToolsHome = (Join-Path $HOME 'tools')
)

$ErrorActionPreference = 'Stop'
$problems = New-Object System.Collections.Generic.List[string]
$mavenVersion = '3.9.9'

# `powershell -File ... -Stacks java,angular` passes ONE string "java,angular", so split it ourselves.
$Stacks = @($Stacks | ForEach-Object { $_ -split '[,\s]+' } | Where-Object { $_ } | ForEach-Object { $_.ToLower() })
$unknown = @($Stacks | Where-Object { $_ -notin @('dotnet', 'java', 'angular') })
if ($unknown.Count -gt 0) { Write-Host "Unknown stack(s): $($unknown -join ', '). Use dotnet, java, angular." -ForegroundColor Red; exit 2 }

function Write-Ok($m)   { Write-Host "[ok]   $m" -ForegroundColor Green }
function Write-Do($m)   { Write-Host "[run]  $m" -ForegroundColor Cyan }
function Write-Warn2($m){ Write-Host "[warn] $m" -ForegroundColor Yellow }
function Write-Bad($m)  { Write-Host "[MISS] $m" -ForegroundColor Red; $script:problems.Add($m) }
function Test-Cmd($n)   { [bool](Get-Command $n -ErrorAction SilentlyContinue) }

# Run a native command and capture stdout+stderr plus the exit code. Never throws on stderr output
# (Windows PowerShell 5.1 turns redirected stderr into errors under -ErrorAction Stop).
function Invoke-Capture([string]$Exe, [string[]]$Arguments) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { $out = & $Exe @Arguments 2>&1 | ForEach-Object { "$_" } } finally { $ErrorActionPreference = $old }
    [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = (@($out) -join "`n") }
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

function Install-WithWinget($id, $label) {
    if (-not (Test-Cmd winget)) { Write-Bad "$label missing and winget is not available. Install $label manually."; return }
    if (-not (Confirm-Step "Install $label with winget?")) { Write-Bad "$label missing (install skipped)."; return }
    Write-Do "winget install --id $id -e"
    & winget install --id $id -e --accept-package-agreements --accept-source-agreements
    Update-SessionPath
}

function Get-FileHashHex($path, $algorithm) { (Get-FileHash -Algorithm $algorithm -LiteralPath $path).Hash.ToLower() }

function Add-UserPath($dir) {
    $user = [Environment]::GetEnvironmentVariable('Path', 'User')
    if (($user -split ';') -contains $dir) { return }
    if (Confirm-Step "Add $dir to your user PATH?") {
        [Environment]::SetEnvironmentVariable('Path', (($user, $dir) | Where-Object { $_ }) -join ';', 'User')
        $env:Path += ";$dir"
        Write-Ok "added $dir to your user PATH (open a new terminal to use it)"
    } else { Write-Warn2 "Not added to PATH. Use the full path or add $dir yourself." }
}

function Install-Zip($label, $url, $expected, $algorithm, $folderName, $binSubdir) {
    $target = Join-Path $ToolsHome $folderName
    if (Test-Path (Join-Path $target $binSubdir)) { Write-Ok "$label already at $target"; Add-UserPath (Join-Path $target $binSubdir); return }
    if (-not (Confirm-Step "Download $label from the official site and unpack it to $target ?")) { Write-Warn2 "$label skipped."; return }
    $zip = Join-Path $env:TEMP ([IO.Path]::GetFileName($url))
    Write-Do "download $url"
    Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
    $actual = Get-FileHashHex $zip $algorithm
    if ($actual -ne $expected.ToLower()) {
        Remove-Item $zip -Force
        Write-Bad "$label download failed the $algorithm check (expected $expected, got $actual). Nothing was installed."
        return
    }
    Write-Ok "$label $algorithm verified"
    New-Item -ItemType Directory -Force $ToolsHome | Out-Null
    $stage = Join-Path $env:TEMP ("sheen-" + [guid]::NewGuid().ToString('N'))
    Expand-Archive -LiteralPath $zip -DestinationPath $stage -Force
    $inner = Get-ChildItem $stage -Directory | Select-Object -First 1
    Move-Item -LiteralPath $inner.FullName -Destination $target
    Remove-Item $zip, $stage -Recurse -Force -ErrorAction SilentlyContinue
    Write-Ok "$label installed at $target"
    Add-UserPath (Join-Path $target $binSubdir)
}

Update-SessionPath
Write-Host "== sheen-dev toolchains: $($Stacks -join ', ') =="

# ---------------------------------------------------------------- .NET
if ($Stacks -contains 'dotnet') {
    Write-Host "`n-- .NET --"
    $sdks = if (Test-Cmd dotnet) { (Invoke-Capture 'dotnet' @('--list-sdks')).Output } else { '' }
    $okSdk = ($sdks -split "`n" | Where-Object { $_ -match '^(8|9|10)\.' } | Select-Object -First 1)
    if ($okSdk) { Write-Ok ".NET SDK present: $okSdk" }
    else { Install-WithWinget 'Microsoft.DotNet.SDK.8' '.NET SDK 8' }
}

# ---------------------------------------------------------------- Java
if ($Stacks -contains 'java') {
    Write-Host "`n-- Java --"
    $javaOk = $false
    if (Test-Cmd java) {
        $v = (Invoke-Capture 'java' @('-version')).Output
        if ($v -match 'version "(\d+)') { if ([int]$Matches[1] -ge 17) { $javaOk = $true; Write-Ok "JDK $($Matches[1]) present" } else { Write-Warn2 "Java $($Matches[1]) found; JDK 17+ is recommended." } }
    }
    if (-not $javaOk) { Install-WithWinget 'EclipseAdoptium.Temurin.21.JDK' 'Eclipse Temurin JDK 21' }

    if (-not $SkipMavenGradle) {
        Write-Host "(Projects with mvnw / gradlew wrappers do not need the global tools below.)"
        if (Test-Cmd mvn) { Write-Ok "Maven already on PATH" }
        else {
            try {
                $base = "https://archive.apache.org/dist/maven/maven-3/$mavenVersion/binaries/apache-maven-$mavenVersion-bin.zip"
                $sum = ((Invoke-WebRequest -Uri "$base.sha512" -UseBasicParsing).Content -split '\s+')[0]
                Install-Zip "Maven $mavenVersion" $base $sum 'SHA512' "apache-maven-$mavenVersion" 'bin'
            } catch { Write-Bad "Maven install failed: $($_.Exception.Message)" }
        }
        if (Test-Cmd gradle) { Write-Ok "Gradle already on PATH" }
        else {
            try {
                $info = Invoke-RestMethod -Uri 'https://services.gradle.org/versions/current' -UseBasicParsing
                $sum = ((Invoke-WebRequest -Uri $info.checksumUrl -UseBasicParsing).Content -split '\s+')[0]
                Install-Zip "Gradle $($info.version)" $info.downloadUrl $sum 'SHA256' "gradle-$($info.version)" 'bin'
            } catch { Write-Bad "Gradle install failed: $($_.Exception.Message)" }
        }
    }
}

# ---------------------------------------------------------------- Angular
if ($Stacks -contains 'angular') {
    Write-Host "`n-- Angular / frontend --"
    if (Test-Cmd node) { Write-Ok "node $((node --version))" } else { Install-WithWinget 'OpenJS.NodeJS.LTS' 'Node.js LTS' }
    $chrome = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe", "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($chrome) { Write-Ok "Chrome present (needed only for Karma tests)" }
    else { Install-WithWinget 'Google.Chrome' 'Google Chrome (needed only for Karma tests)' }
    Write-Host "Angular CLI: not installed globally. build-test runs 'npx ng' from each project's own node_modules."
}

# ---------------------------------------------------------------- summary
Write-Host "`n== Versions =="
foreach ($t in @(@('dotnet', '--version'), @('java', '-version'), @('mvn', '-v'), @('gradle', '-v'), @('node', '--version'), @('npm', '--version'))) {
    if (Test-Cmd $t[0]) { $o = (Invoke-Capture $t[0] @($t[1])).Output -split "`n" | Where-Object { $_ -match '\d+\.\d+' -and $_ -notmatch '^WARNING' } | Select-Object -First 1; Write-Host ("  {0,-7} {1}" -f $t[0], $o) }
    else { Write-Host ("  {0,-7} not found" -f $t[0]) }
}
Write-Host ""
if ($problems.Count -gt 0) {
    Write-Host "Finished with problems:" -ForegroundColor Yellow
    $problems | ForEach-Object { Write-Host " - $_" -ForegroundColor Yellow }
    exit 1
}
Write-Host "Done. Open a NEW terminal so PATH changes apply." -ForegroundColor Green
