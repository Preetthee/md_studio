"""Application entry point.

Dispatches on platform (Phase F): inside the Android APK (python-for-android
sets ANDROID_ARGUMENT, surfaced as config.IS_ANDROID) the Kivy port of the
core flow runs; everywhere else the CustomTkinter desktop app launches.

Desktop startup is crash-proofed: telemetry and global exception hooks come
up before any UI is built, a failure to construct the main window is
reported to Sentry/log and shown in a native dialog instead of vanishing in
a windowed build, and queued telemetry is flushed before exit.
"""

import config


def _show_fatal_error(message: str) -> None:
    """Show a fatal startup error without depending on a working Tk root."""
    title = "MD Studio"
    try:
        import sys

        if sys.platform == "win32":
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, message, title, 0x10)
            return
    except Exception:
        pass
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(title, message)
        root.destroy()
    except Exception:
        pass


def main():
    """Create and launch the MD Studio application."""
    if config.IS_ANDROID:
        from androidui.app import run_android

        run_android()
        return

    from utils import telemetry
    from utils.logger import setup_logging

    setup_logging()
    telemetry.init_telemetry("desktop")
    telemetry.install_exception_hooks("desktop")

    app = None
    try:
        from ui.main_window import MainWindow

        app = MainWindow()
        app.mainloop()
    except Exception as exc:
        # Startup or main-loop failure: log, report, flush, tell the user.
        try:
            from utils import logger

            logger.error("Fatal desktop error: %s", exc)
        except Exception:
            pass
        telemetry.capture_exception(exc)
        telemetry.flush(timeout=3.0)
        if app is not None:
            try:
                app.destroy()
            except Exception:
                pass
        _show_fatal_error(
            "MD Studio could not start or stopped unexpectedly.\n\n"
            f"{type(exc).__name__}: {exc}\n\n"
            "The error was written to the app log and reported for "
            "diagnostics if reporting is available."
        )
        raise SystemExit(1)
    finally:
        try:
            telemetry.flush(timeout=2.0)
        except Exception:
            pass


if __name__ == "__main__":
    main()
