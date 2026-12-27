#!/usr/bin/env bash
# Build "MD Studio.app" with PyInstaller on macOS (dev or CI).
#
# Usage:  bash scripts/build_mac.sh [version]
#
# The optional version (CI passes the release tag) is written to
# Contents/Resources/version.txt; utils/telemetry.py reads it as the Sentry
# release for frozen builds.
#
# Uses the project venv when present, otherwise whatever python3 is on PATH
# (the release workflow in .github/workflows/release.yml relies on that).
#
# Output: dist/MD Studio/MD Studio.app (onedir) with assets/ and tools/
# inside Resources. ExifTool is NOT bundled: the built-in Python engine
# covers MP4/MOV with zero installs, and a system/Homebrew exiftool is
# picked up from PATH when present.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

venvPython="$root/.venv/bin/python"
if [ -x "$venvPython" ]; then
    python="$venvPython"
else
    python="python3"
fi

icon_args=()
if [ -f "assets/icons/logo.icns" ]; then
    icon_args=(--icon "assets/icons/logo.icns")
fi

"$python" -m PyInstaller \
    --noconfirm \
    --name "MD Studio" \
    --windowed \
    "${icon_args[@]}" \
    --add-data "assets:assets" \
    --add-data "tools:tools" \
    --collect-all customtkinter \
    "$root/main.py"

version="${1:-}"
version="${version#v}"
if [ -n "$version" ]; then
    printf '%s\n' "$version" > \
        "$root/dist/MD Studio/MD Studio.app/Contents/Resources/version.txt"
fi

echo "Build complete: $root/dist/MD Studio/MD Studio.app"