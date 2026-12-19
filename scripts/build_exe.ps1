# Build MetaStudio.exe with PyInstaller (dev-only dependency).
#
# Usage:
#   .venv\Scripts\python.exe -m pip install pyinstaller
#   powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1
#
# Output: dist\MetaStudio\MetaStudio.exe (onedir) with assets/ and tools/
# alongside the executable. config.APP_DIR resolves bundled resources from
# the PyInstaller bundle and config.DATA_DIR keeps settings.json/logs next
# to the exe.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

& "$root\.venv\Scripts\python.exe" -m PyInstaller `
    --noconfirm `
    --name MetaStudio `
    --windowed `
    --add-data "assets;assets" `
    --add-data "tools;tools" `
    --collect-all customtkinter `
    "$root\main.py"

Write-Host "Build complete: $root\dist\MetaStudio\MetaStudio.exe"