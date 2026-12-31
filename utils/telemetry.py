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
import threading
import traceback
from pathlib import Path

import config

_attempted = False
_active = False
_hooks_installed = False


def install_exception_hooks(component: str = "desktop") -> None:
    """Report uncaught main-thread and worker-thread exceptions.

    The desktop app runs windowed (no console), so an uncaught error in a
    worker thread or the Tk main loop would otherwise vanish silently and
    leave the UI half-dead. Both hooks write the traceback to the app log,
    send the exception to Sentry when telemetry is active, flush while the
    process is still alive, then print the traceback when a stderr exists.

    Safe to call more than once; never raises into the caller.
    """
    global _hooks_installed
    if _hooks_installed or component != "desktop":
        return
    _hooks_installed = True

    import logging

    log = logging.getLogger("metastudio")

    def _report(kind: str, exc_type, exc_value, exc_tb):
        try:
            text = "".join(
                traceback.format_exception(exc_type, exc_value, exc_tb))
            log.error("Uncaught %s exception: %s\n%s",
                      kind, exc_value, text)
        except Exception:
            text = ""
        try:
            capture_exception((exc_type, exc_value, exc_tb))
            flush(timeout=3.0)
        except Exception:
            pass
        # Best-effort console output for source runs; a windowed build has
        # no stderr and logger/Sentry already hold the details.
        try:
            if sys.stderr is not None:
                sys.stderr.write(text or f"{exc_type.__name__}: {exc_value}\n")
                sys.stderr.flush()
        except Exception:
            pass

    def _sys_hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            return
        _report("main-thread", exc_type, exc_value, exc_tb)

    previous_thread_hook = threading.excepthook

    def _thread_hook(args):
        exc_type = args.exc_type
        if exc_type is SystemExit or (
                isinstance(exc_type, type)
                and issubclass(exc_type, KeyboardInterrupt)):
            try:
                previous_thread_hook(args)
            except Exception:
                pass
            return
        thread_name = getattr(getattr(args, "thread", None), "name", "worker")
        _report(f"thread '{thread_name}'", exc_type, args.exc_value,
                args.exc_traceback)

    try:
        sys.excepthook = _sys_hook
    except Exception:
        pass
    try:
        threading.excepthook = _thread_hook
    except Exception:
        pass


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
