# Buildozer configuration for the Android port of MD Studio (Phase F).
#
# This spec lives at the repository root so the Android APK bundles the same
# source tree the desktop app uses: main.py dispatches on config.IS_ANDROID,
# and only the shared logic (core/, utils/, androidui/, config.py) ships in
# the APK. The desktop-only layers (ui/, tools/, assets/, scripts, tests, CI)
# are excluded below.
#
# The version line is rewritten by .github/workflows/android.yml from the
# release tag before each build; the value here only matters for local
# smoke builds.
#
# Signing: p4a's Gradle template only wires signing for release builds, so
# debug APKs come out signed with the runner's auto-generated
# ~/.android/debug.keystore. CI (.github/workflows/android.yml) strips that
# signature (apksigner would otherwise append a second signer) and re-signs
# with the repo's stable mdstudio-debug.keystore, so every APK shares one
# signature and Android upgrades install cleanly. For local builds,
# re-sign afterwards with the SDK's apksigner (this appends the stable key
# as an extra signer; upgrades still work since it is present):
#   apksigner sign --ks mdstudio-debug.keystore --ks-pass pass:mdstudio \
#     --ks-key-alias mdstudio --key-pass pass:mdstudio \
#     --out bin/<apk> bin/<apk>

[app]
# (str) Title of the application
title = MD Studio

# (str) Package name
package.name = mdstudio

# (str) Package domain (used for the full package identifier)
package.domain = org.preetthee

# (str) Source directory: the repository root
source.dir = .

# (list) Source file extensions to include in the APK
source.include_exts = py,png,json

# (list) Source directories excluded from the APK. The CustomTkinter UI,
# bundled ExifTool, screenshots, docs helpers, and CI never ship on Android;
# the built-in Python engine covers MP4/MOV/JPEG/HEIC there.
source.exclude_dirs = ui, tools, assets, scripts, tests, .github, .venv, bin, .opencode

# (str) Files/dirs to exclude by pattern
source.exclude_pattern = **/__pycache__/**,**/*.pyc,**/*~

# (str) Application versioning; CI replaces this from the release tag
version = 1.0.0

# (list) Application orientation
orientation = portrait

# (str) Launcher icon (read from the repo at build time)
icon.filename = assets/icons/logo.png

# (list) Application requirements: Kivy is the UI toolkit for the APK;
# sentry-sdk reports crashes/errors to Sentry (see utils/telemetry.py).
requirements = python3,kivy,sentry-sdk

# (str) Presplash
# (none yet)

# --- Android build settings -------------------------------------------------

# (int) Android API to target
android.api = 34

# (bool) Answer "y" to SDK licence prompts automatically; CI also
# pre-accepts licences once (see .github/workflows/android.yml) so the
# plain sdkmanager calls buildozer makes for platforms succeed too.
android.accept_sdk_license = true

# (int) Minimum Android API (Android 7.0)
android.minapi = 24

# (list) Target architectures. arm64 only keeps CI build time sane for a
# personal sideload app; add armeabi-v7a later if needed.
android.archs = arm64-v8a

# (list) Permissions. MANAGE_EXTERNAL_STORAGE ("All files access") is
# requested at runtime by androidui/app.py; the legacy storage permissions
# cover Android 10 and below. INTERNET lets the bundled Sentry SDK send
# crash reports.
android.permissions = WRITE_EXTERNAL_STORAGE,READ_EXTERNAL_STORAGE,MANAGE_EXTERNAL_STORAGE,INTERNET

# (bool) Allow the app data to be included in Android backups
android.allow_backup = true

# (str) Pin python-for-android reproducibly. v2026.05.09 is the latest
# tag but predates p4a#3366 (merged 2026-08-24 into develop -- the repo's
# default branch, not master), which fixes the pip/venv stage that rejects
# android wheels ("charset_normalizer ... is not a supported wheel on this
# platform", kivy/buildozer#2051). Clone develop (single-branch makes
# p4a.commit reachable) and hard-reset to the merge commit of #3366 for
# an exact, reproducible pin.
p4a.branch = develop
p4a.commit = 5865575d81d53617784428ee29f57be2716311ea

[buildozer]
# (int) Log level (0 = error only, 1 = info, 2 = debug)
log_level = 2

# (int) Display warning if buildozer is run as root
warn_on_root = 0