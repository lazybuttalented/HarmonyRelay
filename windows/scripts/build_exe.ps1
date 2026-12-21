<#
.SYNOPSIS
    Build a standalone single-file HarmonyRelay.exe for Windows x64 via PyInstaller.

.DESCRIPTION
    Uses windows\.venv\Scripts\python.exe if present (or creates it with -Bootstrap).
    Automatically installs PyInstaller if missing, builds windows\dist\HarmonyRelay.exe,
    and generates windows\dist\SHA256SUMS.txt.

.EXAMPLE
    .\scripts\build_exe.ps1
    .\scripts\build_exe.ps1 -Bootstrap
#>
[CmdletBinding()]
param(
    [switch]$Bootstrap,
    [string]$PyPiMirror = ""
)

$ErrorActionPreference = "Stop"
$WindowsDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$VenvPython = Join-Path $WindowsDir ".venv\Scripts\python.exe"
$SpecPath = Join-Path $WindowsDir "packaging\HarmonyRelay.spec"
$DistDir = Join-Path $WindowsDir "dist"
$BuildDir = Join-Path $WindowsDir "build"

Push-Location $WindowsDir
try {
    if (-not (Test-Path $VenvPython)) {
        if ($Bootstrap) {
            Write-Host "[1/4] Creating virtual environment..." -ForegroundColor Cyan
            python -m venv .venv
        } else {
            throw "Virtual environment not found at $VenvPython. Run with -Bootstrap or create .venv first."
        }
    }

    $pipArgs = @("-m", "pip", "install", "--upgrade")
    if ($PyPiMirror) {
        $pipArgs += @("-i", $PyPiMirror)
    }

    if ($Bootstrap) {
        Write-Host "[2/4] Installing application and build dependencies..." -ForegroundColor Cyan
        & $VenvPython @pipArgs -e ".[build]"
        if ($LASTEXITCODE -ne 0) { throw "Failed to install dependencies." }
    } else {
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        $null = & $VenvPython -c "import PyInstaller" 2>&1
        $hasPyInstaller = ($LASTEXITCODE -eq 0)
        $ErrorActionPreference = $prevEap
        if (-not $hasPyInstaller) {
            Write-Host "[2/4] Installing PyInstaller..." -ForegroundColor Cyan
            $prevEap = $ErrorActionPreference
            $ErrorActionPreference = "Continue"
            if (Get-Command uv -ErrorAction SilentlyContinue) {
                $uvArgs = @("pip", "install", "--python", $VenvPython, "pyinstaller>=6.10.0")
                if ($PyPiMirror) { $uvArgs += @("--index-url", $PyPiMirror) }
                & uv @uvArgs
            } else {
                & $VenvPython @pipArgs "pyinstaller>=6.10.0"
            }
            $installCode = $LASTEXITCODE
            $ErrorActionPreference = $prevEap
            if ($installCode -ne 0) { throw "Failed to install PyInstaller." }
        } else {
            Write-Host "[2/4] PyInstaller already available." -ForegroundColor DarkGray
        }
    }

    Write-Host "[3/4] Running PyInstaller single-file build..." -ForegroundColor Cyan
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $VenvPython -m PyInstaller --clean --noconfirm --distpath $DistDir --workpath $BuildDir $SpecPath
    $buildCode = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    if ($buildCode -ne 0) { throw "PyInstaller build failed." }

    $ExePath = Join-Path $DistDir "HarmonyRelay.exe"
    if (-not (Test-Path $ExePath)) {
        throw "Expected output not found: $ExePath"
    }

    Write-Host "[4/4] Computing SHA-256 checksum..." -ForegroundColor Cyan
    $hash = (Get-FileHash -Path $ExePath -Algorithm SHA256).Hash.ToLowerInvariant()
    "$hash  HarmonyRelay.exe" | Set-Content -Path (Join-Path $DistDir "SHA256SUMS.txt") -Encoding ascii

    $sizeMb = [Math]::Round((Get-Item $ExePath).Length / 1MB, 2)
    Write-Host ""
    Write-Host "Build succeeded!" -ForegroundColor Green
    Write-Host "  Output : $ExePath ($sizeMb MB)"
    Write-Host "  SHA256 : $hash"
}
finally {
    Pop-Location
}
