"""Sentry error and crash reporting for the desktop and Android front ends.

`init_telemetry(component)` is called once as early as possible at startup:
- `run_android()` in androidui/app.py (component "android")
- `main()` in main.py (component "desktop")

Both front ends report to the same Sentry project; the `component` tag and
the release prefix ("md-studio-android@..." / "md-studio-desktop@...") keep
them apart. Production builds are the Android APK and a frozen PyInstaller
bundle; runs from source are "development". Tracing samples 100% of traces
in development and 10% in production; the app logger's INFO-and-above
records are forwarded as Sentry logs (and breadcrumbs).

Telemetry must never break the app: when sentry_sdk is not installed or
initialisation fails, every helper degrades to a no-op. The DSN is a public
client key (config.SENTRY_DSN), overridable with SENTRY_DSN and disabled by
setting that variable to an empty string.
"""

import os
import sys
from pathlib import Path

import config

_attempted = False
_active = False


def _android_version_name() -> str:
    """The APK's versionName (buildozer.spec version), or "" off-device."""
    try:
        from jnius import autoclass

        activity = autoclass("org.kivy.android.PythonActivity").mActivity
        if activity is None:
            return ""
        package = activity.getPackageName()
        info = activity.getPackageManager().getPackageInfo(package, 0)
        return str(getattr(info, "versionName", "") or "")
    except Exception:
        return ""


def _desktop_version() -> str:
    """Version stamped beside a frozen build (version.txt), or ""."""
    candidates = []
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        candidates.append(exe.parent / "version.txt")
        # macOS .app: Contents/MacOS/<exe> -> Contents/Resources/version.txt
        candidates.append(exe.parent.parent / "Resources" / "version.txt")
    candidates.append(Path(config.APP_DIR) / "version.txt")
    for path in candidates:
        try:
            text = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if text:
            return text
    return ""


def _release(component: str) -> str:
    if component == "android":
        version = _android_version_name()
        return f"md-studio-android@{version}" if version else "md-studio-android"
    version = _desktop_version()
    return f"md-studio-desktop@{version}" if version else "md-studio-desktop@dev"


def _install_kivy_exception_hook() -> None:
    """Capture Kivy main-loop / Clock exceptions before the app exits.

    Kivy routes exceptions raised in its event loop through
    kivy.base.ExceptionManager. The handler reports each exception and
    flushes synchronously (the process may be about to die), then returns
    RAISE so Kivy's default crash behavior is unchanged.
    """
    try:
        from kivy.base import ExceptionHandler, ExceptionManager
    except Exception:
        return

    class _SentryExceptionHandler(ExceptionHandler):
        def handle_exception(self, exception):
            capture_exception(exception)
            flush(timeout=3.0)
            return ExceptionManager.RAISE

    try:
        ExceptionManager.add_handler(_SentryExceptionHandler())
    except Exception:
        pass


def init_telemetry(component: str = "desktop") -> bool:
    """Initialise Sentry once for `component` ("desktop" or "android")."""
    global _attempted, _active
    if _attempted:
        return _active
    _attempted = True

    dsn = config.SENTRY_DSN
    if not dsn:
        return False
    try:
        import sentry_sdk
        from sentry_sdk.integrations.logging import LoggingIntegration
    except Exception:
        return False

    try:
        production = component == "android" or bool(getattr(sys, "frozen", False))
        environment = os.environ.get("SENTRY_ENVIRONMENT") or (
            "production" if production else "development")
        release = os.environ.get("SENTRY_RELEASE") or _release(component)
        sentry_sdk.init(
            dsn=dsn,
            environment=environment,
            release=release,
            traces_sample_rate=0.1 if production else 1.0,
            integrations=[LoggingIntegration()],
            _experiments={"agent_setup_complete": True},
        )
        sentry_sdk.set_tag("component", component)
        sentry_sdk.set_tag(
            "platform", "android" if config.IS_ANDROID else sys.platform)
        _active = True
        if component == "android":
            _install_kivy_exception_hook()
        return True
    except Exception:
        return False


def capture_exception(error=None) -> None:
    """Report an exception (instance or exc_info tuple); no-op if inactive."""
    if not _active:
        return
    try:
        import sentry_sdk

        sentry_sdk.capture_exception(error)
    except Exception:
        pass


def flush(timeout: float = 2.0) -> None:
    """Block up to `timeout` seconds so queued events leave the process."""
    if not _active:
        return
    try:
        import sentry_sdk

        sentry_sdk.flush(timeout=timeout)
    except Exception:
        pass
