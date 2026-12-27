#!/usr/bin/env bash
# Build "MD Studio.app" with PyInstaller on macOS (dev or CI).
#
# Usage:  bash scripts/build_mac.sh [version]
#
# The optional version (CI passes the release tag) is written beside the
# executable (dist/MD Studio/version.txt, which is what the release zip
# ships) and into the .app bundle's Contents/Resources/version.txt when
# PyInstaller produces one; utils/telemetry.py reads it as the Sentry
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
    # PyInstaller's macOS onedir output is dist/MD Studio/ (executable +
    # _internal/), which is what release.yml zips; the BUNDLE is a sibling
    # dist/MD Studio.app, not nested inside the onedir folder.
    printf '%s\n' "$version" > "$root/dist/MD Studio/version.txt"
    app_resources="$root/dist/MD Studio.app/Contents/Resources"
    if [ -d "$app_resources" ]; then
        printf '%s\n' "$version" > "$app_resources/version.txt"
    fi
fi

echo "Build complete: $root/dist/MD Studio (+ dist/MD Studio.app)"