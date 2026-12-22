"""WinUI-style theme tokens, Windows system-theme tracking and motion helpers."""
from __future__ import annotations

import os
import sys
from ctypes import byref, c_int, windll
from ctypes.wintypes import DWORD

from PySide6.QtCore import QEasingCurve, QObject, QPropertyAnimation, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget
from qfluentwidgets import Theme, isDarkTheme, qconfig, setTheme, setThemeColor, themeColor


def system_accent_color() -> QColor:
    """Return the current Windows accent color without adding a WinRT dependency."""
    if sys.platform == "win32":
        try:
            value = DWORD()
            opaque = c_int()
            # DwmGetColorizationColor returns an AARRGGBB color value.
            if windll.dwmapi.DwmGetColorizationColor(byref(value), byref(opaque)) == 0:
                color = QColor(
                    (value.value >> 16) & 0xFF,
                    (value.value >> 8) & 0xFF,
                    value.value & 0xFF,
                )
                if color.isValid() and color.name() != "#000000":
                    return color
        except (AttributeError, OSError, ValueError):
            pass
    return QColor(themeColor())


def system_uses_dark_theme() -> bool:
    hints = QGuiApplication.styleHints()
    scheme = hints.colorScheme()
    if scheme == Qt.ColorScheme.Dark:
        return True
    if scheme == Qt.ColorScheme.Light:
        return False
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
        except (OSError, FileNotFoundError):
            pass
    return isDarkTheme()


def animations_enabled() -> bool:
    if os.environ.get("SUBTITLE_STUDIO_REDUCE_MOTION", "").lower() in {"1", "true", "yes"}:
        return False
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as key:
                return str(winreg.QueryValueEx(key, "ClientAreaAnimation")[0]) != "0"
        except (OSError, FileNotFoundError):
            pass
    return True


def _clear_opacity_effect(widget: QWidget, effect: QGraphicsOpacityEffect) -> None:
    """Drop an opacity effect once its animation ends, unless a newer one took over."""
    if widget.graphicsEffect() is effect:
        widget.setGraphicsEffect(None)


def fade_in(widget: QWidget, duration: int = 180) -> None:
    """Explain a project-level content replacement with a short, cancellable fade."""
    if not animations_enabled() or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return
    previous = getattr(widget, "_fluent_fade_animation", None)
    if previous is not None:
        previous.stop()
    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"opacity", widget)
    animation.setDuration(duration)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(QEasingCurve.OutCubic)
    # Remove the effect when the fade completes; leaving it applied forces the
    # widget (and its children) into permanent offscreen rendering, which blurs
    # text and costs a repaint on every frame.
    animation.finished.connect(lambda: _clear_opacity_effect(widget, effect))
    widget._fluent_fade_animation = animation
    animation.start()


class SystemThemeController(QObject):
    """Follow Windows light/dark mode and accent-color changes in real time."""

    accentChanged = Signal(QColor)
    darkChanged = Signal(bool)
    changed = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._accent = QColor()
        self._dark: bool | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(1500)
        self._timer.timeout.connect(self.sync)
        QGuiApplication.styleHints().colorSchemeChanged.connect(self.sync)

    def start(self) -> None:
        self.sync()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def sync(self, *_args) -> None:
        accent = system_accent_color()
        dark = system_uses_dark_theme()
        accent_changed = accent != self._accent
        dark_changed = dark != self._dark
        if not accent_changed and not dark_changed:
            return
        self._accent = QColor(accent)
        self._dark = dark
        # Lazy style updates avoid rebuilding the same QSS twice during one change.
        if accent_changed:
            setThemeColor(accent, lazy=True)
        if dark_changed:
            setTheme(Theme.DARK if dark else Theme.LIGHT, lazy=True)
        if accent_changed:
            self.accentChanged.emit(QColor(accent))
        if dark_changed:
            self.darkChanged.emit(dark)
        self.changed.emit()


def surface_colors() -> dict[str, str]:
    dark = isDarkTheme()
    return {
        "window": "#202020" if dark else "#F3F3F3",
        "surface": "#2B2B2B" if dark else "#FFFFFF",
        "surface_alt": "#272727" if dark else "#F9F9F9",
        "text": "#FFFFFF" if dark else "#1B1B1B",
        "secondary": "#B8B8B8" if dark else "#606060",
        "border": "#454545" if dark else "#E0E0E0",
        "disabled": "#777777" if dark else "#9A9A9A",
        "accent": themeColor().name(),
    }


def apply_dialog_surface(dialog: QWidget) -> None:
    colors = surface_colors()
    dialog.setStyleSheet(
        f"QDialog {{ background:{colors['window']}; color:{colors['text']}; }}"
        f"QLabel {{ color:{colors['text']}; background:transparent; }}"
    )
