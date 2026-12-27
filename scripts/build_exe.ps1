# Build MD Studio.exe with PyInstaller (dev-only dependency).
#
# Usage:
#   .venv\Scripts\python.exe -m pip install pyinstaller
#   powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1 [-Version 1.5.0]
#
# `-Version` stamps version.txt beside the executable; utils/telemetry.py
# reads it as the Sentry release for frozen builds (CI passes the tag).
#
# Uses the project venv when present, otherwise whatever python is on PATH
# (the release workflow in .github/workflows/release.yml relies on that).
#
# Output: dist\MD Studio\MD Studio.exe (onedir) with assets/ and tools/
# alongside the executable. config.APP_DIR resolves bundled resources from
# the PyInstaller bundle and config.DATA_DIR keeps settings.json/logs next
# to the exe.

param([string]$Version = "")

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

$venvPython = "$root\.venv\Scripts\python.exe"
$python = if (Test-Path $venvPython) { $venvPython } else { "python" }

& $python -m PyInstaller `
    --noconfirm `
    --name "MD Studio" `
    --windowed `
    --icon "assets\icons\logo.ico" `
    --add-data "assets;assets" `
    --add-data "tools;tools" `
    --collect-all customtkinter `
    "$root\main.py"

if ($Version) {
    $stamp = "$root\dist\MD Studio\version.txt"
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($stamp, $Version.Trim() + "`n", $utf8NoBom)
    Write-Host "Version stamp: $stamp ($($Version.Trim()))"
}

Write-Host "Build complete: $root\dist\MD Studio\MD Studio.exe"