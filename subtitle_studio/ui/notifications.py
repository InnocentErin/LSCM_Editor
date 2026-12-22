"""Message history, Fluent dialogs and hover-pausing countdown toasts."""
from __future__ import annotations

from datetime import datetime
import os

from PySide6.QtCore import (
    QEasingCurve, QElapsedTimer, QObject, QPoint, QPropertyAnimation, Qt, QTimer, Signal,
)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QDialog, QGraphicsOpacityEffect, QHBoxLayout, QVBoxLayout
from qfluentwidgets import (
    BodyLabel, CaptionLabel, CardWidget, FluentIcon, MessageBox, PlainTextEdit,
    PrimaryPushButton, ProgressBar, PushButton, StrongBodyLabel, TransparentToolButton,
    qconfig,
)

from .theme import animations_enabled, apply_dialog_surface, fade_in, surface_colors


class MessageCenter(QObject):
    """In-memory message history; it no longer occupies space in the main layout."""

    messageLogged = Signal(str, str)
    changed = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.entries: list[tuple[str, str, str]] = []

    def log(self, message: str, level: str = "信息") -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.entries.append((timestamp, level, message))
        self.entries = self.entries[-300:]
        self.messageLogged.emit(message, level)
        self.changed.emit()

    def clear(self) -> None:
        self.entries.clear()
        self.changed.emit()

    def as_text(self) -> str:
        return "\n".join(f"[{time}] [{level}] {message}" for time, level, message in self.entries)


class MessageCenterDialog(QDialog):
    def __init__(self, messages: MessageCenter, parent=None):
        super().__init__(parent)
        self.messages = messages
        self.setWindowTitle("消息中心")
        self.resize(720, 500)
        self.setMinimumSize(520, 360)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(14)
        title = StrongBodyLabel("消息中心")
        title.setStyleSheet("font-size:20px;")
        layout.addWidget(title)
        subtitle = CaptionLabel("保留最近 300 条操作、注意与错误消息。")
        layout.addWidget(subtitle)
        self.output = PlainTextEdit()
        self.output.setReadOnly(True)
        self.output.document().setMaximumBlockCount(300)
        layout.addWidget(self.output, 1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        clear = PushButton("清空消息")
        clear.clicked.connect(self.messages.clear)
        close = PrimaryPushButton("关闭")
        close.clicked.connect(self.hide)
        buttons.addWidget(clear)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.messages.changed.connect(self.refresh)
        qconfig.themeChangedFinished.connect(lambda: apply_dialog_surface(self))
        apply_dialog_surface(self)
        self.refresh()

    def refresh(self) -> None:
        self.output.setPlainText(self.messages.as_text())
        scrollbar = self.output.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh()
        fade_in(self)


def show_message(parent, title: str, content: str, confirm: bool = False) -> bool:
    """Show a Fluent modal message while keeping existing call sites synchronous."""
    box = MessageBox(title, content, parent)
    box.yesButton.setText("是" if confirm else "确定")
    box.cancelButton.setText("取消")
    if not confirm:
        box.cancelButton.hide()
    return bool(box.exec()) if confirm else (box.exec() >= 0 and False)


class ToastBubble(CardWidget):
    """A five-second notification with an accurate, pausable countdown."""

    closed = Signal(object)

    def _normalBackgroundColor(self) -> QColor:
        # Solid, theme-following surface instead of CardWidget's default
        # semi-transparent white, so the bubble reads clearly over any content.
        return QColor(surface_colors()["surface"])

    def _hoverBackgroundColor(self) -> QColor:
        return QColor(surface_colors()["surface"])

    def _pressedBackgroundColor(self) -> QColor:
        return QColor(surface_colors()["surface"])

    def __init__(self, message: str, level: str = "信息", parent=None, duration_ms: int = 5000):
        super().__init__(parent)
        self.duration_ms = duration_ms
        self.remaining_ms = duration_ms
        self._paused = False
        self._closing = False
        self._elapsed = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self.setMinimumWidth(320)
        self.setMaximumWidth(440)
        self.setCursor(Qt.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 10, 5)
        layout.setSpacing(9)
        row = QHBoxLayout()
        row.setSpacing(8)
        icon = FluentIcon.INFO if level not in {"错误", "注意"} else FluentIcon.CANCEL
        icon_label = TransparentToolButton(icon)
        icon_label.setEnabled(False)
        icon_label.setFixedSize(24, 24)
        row.addWidget(icon_label, 0, Qt.AlignTop)
        text_column = QVBoxLayout()
        text_column.setSpacing(3)
        title = StrongBodyLabel(level)
        self.text = BodyLabel(message)
        self.text.setWordWrap(True)
        self.text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        text_column.addWidget(title)
        text_column.addWidget(self.text)
        row.addLayout(text_column, 1)
        self.close_button = TransparentToolButton(FluentIcon.CLOSE)
        self.close_button.setFixedSize(28, 28)
        self.close_button.setToolTip("关闭消息")
        self.close_button.clicked.connect(self.close)
        row.addWidget(self.close_button, 0, Qt.AlignTop)
        layout.addLayout(row)
        self.progress = ProgressBar(useAni=False)
        self.progress.setRange(0, duration_ms)
        self.progress.setValue(duration_ms)
        self.progress.setFixedHeight(3)
        self.progress.setAccessibleName("消息自动关闭倒计时")
        layout.addWidget(self.progress)

    def start(self) -> None:
        self.remaining_ms = self.duration_ms
        self._elapsed.start()
        self._timer.start()
        self.show()
        fade_in(self, 150)

    def _tick(self) -> None:
        if self._paused or self._closing:
            return
        remaining = max(0, self.remaining_ms - self._elapsed.elapsed())
        self.progress.setValue(remaining)
        if remaining <= 0:
            self.close()

    def enterEvent(self, event) -> None:
        if not self._closing and not self._paused:
            self.remaining_ms = max(0, self.remaining_ms - self._elapsed.elapsed())
            self.progress.setValue(self.remaining_ms)
            self._paused = True
            self._timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if not self._closing and self._paused and self.remaining_ms > 0:
            self._paused = False
            self._elapsed.restart()
            self._timer.start()
        super().leaveEvent(event)

    def close(self) -> bool:
        if self._closing:
            return True
        self._closing = True
        self._timer.stop()
        self.closed.emit(self)
        if animations_enabled() and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            effect = QGraphicsOpacityEffect(self)
            self.setGraphicsEffect(effect)
            animation = QPropertyAnimation(effect, b"opacity", self)
            animation.setDuration(140)
            animation.setStartValue(1.0)
            animation.setEndValue(0.0)
            animation.setEasingCurve(QEasingCurve.InCubic)
            animation.finished.connect(self.deleteLater)
            self._close_animation = animation
            animation.start()
        else:
            self.deleteLater()
        return True


class ToastManager(QObject):
    """Own and stack a small number of notifications above the main window."""

    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self._bubbles: list[ToastBubble] = []

    @property
    def bubbles(self) -> tuple[ToastBubble, ...]:
        return tuple(self._bubbles)

    def show(self, message: str, level: str = "信息") -> ToastBubble:
        if len(self._bubbles) >= 4:
            self._bubbles[0].close()
        bubble = ToastBubble(message, level, self.host)
        bubble.closed.connect(self._remove)
        self._bubbles.append(bubble)
        bubble.adjustSize()
        bubble.start()
        self.reposition(animated=False)
        bubble.raise_()
        return bubble

    def _remove(self, bubble: ToastBubble) -> None:
        if bubble in self._bubbles:
            self._bubbles.remove(bubble)
            self.reposition()

    def reposition(self, animated: bool = True) -> None:
        margin = 20
        y = self.host.height() - margin
        for bubble in reversed(self._bubbles):
            bubble.adjustSize()
            y -= bubble.height()
            target = QPoint(max(margin, self.host.width() - bubble.width() - margin), max(margin, y))
            if not bubble.isVisible() or not animated or not animations_enabled():
                bubble.move(target)
            elif bubble.pos() != target:
                animation = QPropertyAnimation(bubble, b"pos", bubble)
                animation.setDuration(150)
                animation.setEndValue(target)
                animation.setEasingCurve(QEasingCurve.OutCubic)
                bubble._move_animation = animation
                animation.start()
            y -= 10

    def clear(self) -> None:
        for bubble in list(self._bubbles):
            bubble.close()
