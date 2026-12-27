"""Application entry point.

Dispatches on platform (Phase F): inside the Android APK (python-for-android
sets ANDROID_ARGUMENT, surfaced as config.IS_ANDROID) the Kivy port of the
core flow runs; everywhere else the CustomTkinter desktop app launches.
"""

import config


def main():
    """Create and launch the MD Studio application."""
    if config.IS_ANDROID:
        from androidui.app import run_android

        run_android()
        return

    from utils.logger import setup_logging
    from utils.telemetry import init_telemetry
    from ui.main_window import MainWindow

    setup_logging()
    init_telemetry("desktop")
    app = MainWindow()
    app.mainloop()


if __name__ == "__main__":
    main()