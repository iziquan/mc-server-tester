"""Modern PyQt6 GUI package for mc-server-tester."""
from __future__ import annotations

import sys


def launch_gui() -> int:
    try:
        from PyQt6.QtGui import QFont
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        print(
            "Error: PyQt6 is required to launch the modern GUI.\n"
            "Run: pip install PyQt6\n"
            "(Or use the zero-dependency CLI mode: python mcstress.py --help)",
            file=sys.stderr,
        )
        return 1

    from .. import __app_name__
    from .main_window import MainWindow
    from .theme import build_stylesheet

    app = QApplication.instance()
    owns_app = app is None
    if app is None:
        app = QApplication(sys.argv)
    # Use Fusion style so Windows 11 native light-mode primitives don't collide with dark QSS
    app.setStyle("Fusion")
    app.setApplicationName(__app_name__)
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(build_stylesheet())

    window = MainWindow()
    window.show()
    if owns_app:
        return app.exec()
    return 0
