from utils.logger import setup_logging
from ui.main_window import MainWindow


def main():
    """Create and launch the MetaStudio application."""
    setup_logging()
    app = MainWindow()
    app.mainloop()


if __name__ == "__main__":
    main()