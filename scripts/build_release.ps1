<#
.SYNOPSIS
  Build Cinora onedir bundle, optional portable Cinora.exe, and Inno Setup installer.
#>
param(
    [switch]$SkipTests,
    [switch]$IncludePortable,
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $Root

$Pyproject = Get-Content -Path "pyproject.toml" -Raw
if ($Pyproject -notmatch 'version\s*=\s*"([^"]+)"') {
    throw "Could not read version from pyproject.toml"
}
$Version = $Matches[1]
Write-Host "Building Cinora v$Version..." -ForegroundColor Cyan

$Python = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "python" }
$PyInstaller = if (Test-Path ".venv\Scripts\pyinstaller.exe") { ".venv\Scripts\pyinstaller.exe" } else { "pyinstaller" }
$Pytest = if (Test-Path ".venv\Scripts\pytest.exe") { ".venv\Scripts\pytest.exe" } else { "pytest" }

if (-not $SkipTests) {
    Write-Host "Running pytest..." -ForegroundColor Cyan
    $env:QT_QPA_PLATFORM = "offscreen"
    & $Pytest -v
    if ($LASTEXITCODE -ne 0) { throw "Tests failed." }
}

if (Test-Path "dist\Cinora") { Remove-Item "dist\Cinora" -Recurse -Force }
if (Test-Path "dist\installer") { Remove-Item "dist\installer" -Recurse -Force }
New-Item -ItemType Directory -Path "dist\installer" -Force | Out-Null

Write-Host "Stamping resources\build_info.json..." -ForegroundColor Cyan
$Sha = (git rev-parse HEAD 2>$null)
$BuiltAt = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
@{ version = $Version; commit_sha = "$Sha"; built_at = $BuiltAt } |
    ConvertTo-Json | Set-Content -Path "resources\build_info.json" -Encoding UTF8

Write-Host "Building PyInstaller onedir bundle (dist\Cinora\)..." -ForegroundColor Cyan
$env:CINORA_ONEFILE = "0"
& $PyInstaller --noconfirm cinora.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller onedir build failed." }

Write-Host "Smoke-testing frozen binary..." -ForegroundColor Cyan
$env:QT_QPA_PLATFORM = "offscreen"
$VerOut = Join-Path $env:TEMP "cinora_version.txt"
$VerErr = Join-Path $env:TEMP "cinora_version_err.txt"
$p = Start-Process -FilePath "dist\Cinora\Cinora.exe" -ArgumentList "--version" -Wait -PassThru -NoNewWindow -RedirectStandardOutput $VerOut -RedirectStandardError $VerErr
if ($p.ExitCode -ne 0) { throw "Frozen --version failed with exit code $($p.ExitCode)." }
Get-Content $VerOut
$SmokeOut = Join-Path $env:TEMP "cinora_smoke.txt"
$SmokeErr = Join-Path $env:TEMP "cinora_smoke_err.txt"
$p = Start-Process -FilePath "dist\Cinora\Cinora.exe" -ArgumentList "--smoke-test" -Wait -PassThru -NoNewWindow -RedirectStandardOutput $SmokeOut -RedirectStandardError $SmokeErr
if ($p.ExitCode -ne 0) {
    Get-Content $SmokeErr -ErrorAction SilentlyContinue
    throw "Frozen --smoke-test failed with exit code $($p.ExitCode)."
}
Get-Content $SmokeOut

$CheckFiles = @()

if ($IncludePortable) {
    Write-Host "Building portable single-file dist\Cinora.exe..." -ForegroundColor Cyan
    if (Test-Path "dist\Cinora.exe") { Remove-Item "dist\Cinora.exe" -Force }
    $env:CINORA_ONEFILE = "1"
    & $PyInstaller --noconfirm cinora.spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller portable build failed." }
    $env:CINORA_ONEFILE = "0"
    $CheckFiles += (Get-Item "dist\Cinora.exe")
}

if (-not $SkipInstaller) {
    $IsccCandidates = @(
        (Get-Command ISCC.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
        "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe"
    ) | Where-Object { $_ -and (Test-Path $_) }

    $Iscc = $IsccCandidates | Select-Object -First 1
    if (-not $Iscc) {
        throw "Inno Setup 6 (ISCC.exe) not found. Install via: winget install JRSoftware.InnoSetup"
    }

    Write-Host "Compiling Inno Setup installer via $Iscc..." -ForegroundColor Cyan
    & $Iscc "/DMyAppVersion=$Version" "installer\cinora.iss"
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup compilation failed." }

    $SetupExe = "dist\installer\Cinora-Setup-v$Version.exe"
    if (-not (Test-Path $SetupExe)) {
        throw "Expected installer not found at $SetupExe"
    }
    $CheckFiles += (Get-Item $SetupExe)
}

if ($CheckFiles.Count -gt 0) {
    $Sums = foreach ($file in $CheckFiles) {
        $hash = (Get-FileHash -Path $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        "$hash  $($file.Name)"
    }
    $SumsPath = "dist\installer\SHA256SUMS.txt"
    $Sums | Set-Content -Path $SumsPath -Encoding ASCII
    Write-Host "`nBuilt release artifacts:" -ForegroundColor Green
    $CheckFiles | Select-Object Name, Length | Format-Table -AutoSize
    Get-Content $SumsPath
}
