"""Application entry point: python main.py"""
from __future__ import annotations

import os
import sys


def resource_path(relative: str) -> str:
    """Locate a bundled resource, working both from source and in PyInstaller builds."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, relative)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), relative)


def main() -> int:
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication
    from subtitle_studio.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("歌词字幕 · 事件故事板转换器")
    app.setApplicationDisplayName("歌词字幕 · 事件故事板转换器")
    app.setWindowIcon(QIcon(resource_path("app.ico")))
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
