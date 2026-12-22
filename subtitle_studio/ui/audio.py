"""Audio toolbar controls and the table's vertical playback timeline."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QFontDatabase, QIcon, QPainter, QPainterPath, QPen, QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QTableWidget, QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, FluentIcon, PushButton, Slider, ToolButton, isDarkTheme, themeColor

from ..models.common import SubtitleItem
from ..services.audio_timing import (
    TimelineLayout, build_timeline_layout, item_display_end,
    playback_intensity, timeline_duration,
)
from .theme import surface_colors

_ICON_DISABLED = "#7A7A7A"


def _paint_shape(painter: QPainter, kind: str, color: QColor) -> None:
    """Draw one transport glyph into a 16x16 coordinate space."""
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    if kind == "play":
        path = QPainterPath()
        path.moveTo(3.0, 2.0)
        path.lineTo(14.0, 8.0)
        path.lineTo(3.0, 14.0)
        path.closeSubpath()
        painter.drawPath(path)
    elif kind == "pause":
        painter.drawRoundedRect(QRectF(3.0, 3.0, 3.4, 10.0), 1.2, 1.2)
        painter.drawRoundedRect(QRectF(9.6, 3.0, 3.4, 10.0), 1.2, 1.2)
    elif kind == "return":
        painter.drawRoundedRect(QRectF(2.0, 3.0, 2.6, 10.0), 1.0, 1.0)
        path = QPainterPath()
        path.moveTo(6.2, 8.0)
        path.lineTo(13.0, 3.0)
        path.lineTo(13.0, 13.0)
        path.closeSubpath()
        painter.drawPath(path)
    elif kind == "stop":
        painter.drawRoundedRect(QRectF(3.5, 3.5, 9.0, 9.0), 1.8, 1.8)
    elif kind == "replay":
        pen = QPen(color, 2.0)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawArc(QRectF(3.5, 3.5, 9.0, 9.0), 30 * 16, -300 * 16)
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(QPolygonF([
            QPointF(12.2, 3.5),
            QPointF(8.1, 1.7),
            QPointF(8.1, 5.3),
        ]))
    elif kind == "note":
        painter.drawEllipse(QRectF(2.5, 11.5, 4.2, 3.2))
        painter.setPen(QPen(color, 1.6))
        painter.drawLine(QPointF(6.4, 12.5), QPointF(6.4, 3.5))
        painter.setPen(Qt.NoPen)
        path = QPainterPath()
        path.moveTo(6.4, 3.5)
        path.lineTo(10.6, 4.4)
        path.lineTo(6.4, 6.6)
        path.closeSubpath()
        painter.drawPath(path)


def _make_icon(kind: str) -> QIcon:
    """A vector icon with a normal and a dimmed (disabled) variant."""
    icon = QIcon()
    normal = "#FFFFFF" if isDarkTheme() else "#1B1B1B"
    for hex_color, mode in ((normal, QIcon.Normal), (_ICON_DISABLED, QIcon.Disabled)):
        pixmap = QPixmap(16, 16)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        _paint_shape(painter, kind, QColor(hex_color))
        painter.end()
        icon.addPixmap(pixmap, mode)
    return icon


class _TransportButton(ToolButton):
    """A compact Fluent icon button that can also mark the active playback state."""

    def __init__(self, kind: str, tooltip: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.kind = kind
        self.refresh_icon()
        self.setIconSize(QSize(16, 16))
        self.setToolTip(tooltip)
        self.setFixedSize(34, 32)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setProperty("active", False)

    def refresh_icon(self) -> None:
        self.setIcon(_make_icon(self.kind))

    def set_active(self, active: bool) -> None:
        if self.property("active") == active:
            return
        self.setProperty("active", active)
        style = self.style()
        style.unpolish(self)
        style.polish(self)


class SeekSlider(Slider):
    """Horizontal seek slider that mirrors the vertical timeline cursor.

    qfluentwidgets' ``Slider`` routes groove clicks through ``clicked`` /
    ``sliderMoved`` but handle presses through ``sliderPressed`` /
    ``sliderReleased``, so a single seek wiring is fragile. This subclass
    normalises both interaction paths into ``seekRequested`` (raw slider value)
    plus a ``scrubbingChanged`` flag, so the control behaves exactly like the
    timeline cursor: it tracks playback and accepts click/drag seeks.
    """

    seekRequested = Signal(int)      # raw slider value (minimum..maximum)
    scrubbingChanged = Signal(bool)  # True while the user is clicking/dragging

    def __init__(self, orientation: Qt.Orientation, parent: QWidget | None = None):
        super().__init__(orientation, parent)
        self._scrubbing = False
        # The child handle marks the interaction window even though the value
        # only follows once the pointer reaches the groove.
        self.sliderPressed.connect(self._begin_scrub)
        self.sliderReleased.connect(self._end_scrub)

    @property
    def scrubbing(self) -> bool:
        return self._scrubbing

    def _begin_scrub(self) -> None:
        if not self._scrubbing:
            self._scrubbing = True
            self.scrubbingChanged.emit(True)

    def _end_scrub(self) -> None:
        if self._scrubbing:
            self._scrubbing = False
            self.scrubbingChanged.emit(False)

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            return super().mousePressEvent(event)
        super().mousePressEvent(event)  # jumps the value and emits clicked
        self._begin_scrub()
        self.seekRequested.emit(self.value())

    def mouseMoveEvent(self, event) -> None:
        super().mouseMoveEvent(event)  # tracks the value and emits sliderMoved
        if event.buttons() & Qt.LeftButton:
            self.seekRequested.emit(self.value())

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.seekRequested.emit(self.value())
        super().mouseReleaseEvent(event)
        self._end_scrub()


class _MarqueeLabel(QWidget):
    """Single-line path text that scrolls horizontally when it overflows.

    Short paths render left-aligned and stay put; long paths scroll in a
    seamless loop.  Hovering pauses the scroll so the user can read the full
    path, and the full text is always available as a tooltip.
    """

    _GAP = 48.0  # pixel gap between the two copies used for the seamless loop

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._text = ""
        self._offset = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._advance)
        self.setMinimumHeight(20)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_text(self, text: str) -> None:
        self._text = text
        self._offset = 0.0
        self.setToolTip(text or "")
        self.update()
        self._refresh_scrolling()

    def _text_width(self) -> int:
        return self.fontMetrics().horizontalAdvance(self._text) if self._text else 0

    def _refresh_scrolling(self) -> None:
        if self._text_width() > self.width():
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
            self._offset = 0.0

    def _advance(self) -> None:
        limit = self._text_width() + self._GAP
        self._offset += 1.0
        if self._offset >= limit:
            self._offset = 0.0
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._refresh_scrolling()

    def enterEvent(self, event) -> None:
        self._timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._refresh_scrolling()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QColor(surface_colors()["secondary"]))
        if not self._text:
            return
        text_width = self._text_width()
        if text_width <= self.width():
            rect = self.rect().adjusted(4, 0, -4, 0)
            painter.drawText(rect, Qt.AlignLeft | Qt.AlignVCenter, self._text)
            return
        metrics = self.fontMetrics()
        baseline = (self.height() + metrics.ascent() - metrics.descent()) // 2
        painter.save()
        painter.setClipRect(self.rect())
        x = -self._offset
        painter.drawText(QPointF(x, baseline), self._text)
        painter.drawText(QPointF(x + text_width + self._GAP, baseline), self._text)
        painter.restore()


class AudioControls(QWidget):
    """Fluent transport controls and a seekable playback progress slider."""

    importRequested = Signal()
    playRequested = Signal()
    pauseRequested = Signal()
    returnRequested = Signal()
    stopRequested = Signal()
    replayRequested = Signal()
    seekRequested = Signal(float)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(5)

        self.import_button = PushButton(FluentIcon.MUSIC, "音频导入")
        self.import_button.setIconSize(QSize(16, 16))
        self.import_button.setToolTip("导入打轴音频")
        self.import_button.setFixedHeight(32)
        self.import_button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        self.play_button = _TransportButton("play", "播放")
        self.pause_button = _TransportButton("pause", "暂停（停留在当前位置）")
        self.return_button = _TransportButton("return", "暂停后回到播放点")
        self.stop_button = _TransportButton("stop", "停止并返回 0")
        self.replay_button = _TransportButton("replay", "重新播放")

        self.path_label = _MarqueeLabel()
        self.path_label.setToolTip("当前打轴音频路径")

        self.time_label = BodyLabel("0.000 / 0.000")
        self.time_label.setObjectName("playbackTime")
        self.time_label.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.time_label.setAlignment(Qt.AlignCenter)
        self.time_label.setMinimumWidth(132)
        self.time_label.setToolTip("当前播放时间 / 音频总时长（秒，毫秒精度）")

        for widget in (
            self.import_button, self.play_button, self.pause_button,
            self.return_button, self.stop_button, self.replay_button,
        ):
            controls.addWidget(widget)
        controls.addWidget(self.path_label, 1)
        controls.addWidget(self.time_label)
        layout.addLayout(controls)

        self.progress = SeekSlider(Qt.Horizontal)
        self.progress.setRange(0, 10000)
        self.progress.setValue(0)
        self.progress.setAccessibleName("音频播放进度")
        self.progress.setToolTip("点击或拖动调整播放位置")
        layout.addWidget(self.progress)

        self.import_button.clicked.connect(self.importRequested.emit)
        self.play_button.clicked.connect(self.playRequested.emit)
        self.pause_button.clicked.connect(self.pauseRequested.emit)
        self.return_button.clicked.connect(self.returnRequested.emit)
        self.stop_button.clicked.connect(self.stopRequested.emit)
        self.replay_button.clicked.connect(self.replayRequested.emit)
        self.progress.seekRequested.connect(self._seek_from_value)
        self.progress.scrubbingChanged.connect(self._set_scrubbing)
        self._loaded = False
        self._playing = False
        self._duration = 0.0
        self._scrubbing = False
        self._update_buttons()

    def set_loaded(self, loaded: bool) -> None:
        self._loaded = loaded
        self._update_buttons()

    def set_playing(self, playing: bool) -> None:
        self._playing = playing
        self._update_buttons()

    def set_frame(self, position: float, duration: float) -> None:
        self.time_label.setText(f"{position:.3f} / {duration:.3f}")
        self._duration = max(0.0, duration)
        if not self._scrubbing:
            value = round(position / duration * self.progress.maximum()) if duration > 0 else 0
            self.progress.setValue(max(0, min(self.progress.maximum(), value)))

    def set_source(self, path: str) -> None:
        self.path_label.set_text(path)
        self.import_button.setToolTip(f"当前音频：{path}\n点击更换打轴音频")

    def refresh_theme(self) -> None:
        self.import_button.setIcon(FluentIcon.MUSIC)
        for button in (
            self.play_button, self.pause_button, self.return_button,
            self.stop_button, self.replay_button,
        ):
            button.refresh_icon()
        self.path_label.update()
        self.update()

    def _set_scrubbing(self, scrubbing: bool) -> None:
        self._scrubbing = scrubbing

    def _seek_from_value(self, value: int) -> None:
        if self._loaded and self._duration > 0:
            self.seekRequested.emit(value / self.progress.maximum() * self._duration)

    def _update_buttons(self) -> None:
        has_audio = self._loaded
        self.play_button.setEnabled(has_audio and not self._playing)
        self.pause_button.setEnabled(has_audio and self._playing)
        for button in (self.return_button, self.stop_button, self.replay_button):
            button.setEnabled(has_audio)
        self.progress.setEnabled(has_audio and self._duration > 0)
        self.play_button.set_active(has_audio and self._playing)
        self.pause_button.set_active(has_audio and not self._playing)


class AudioTimelineWidget(QWidget):
    """Paint subtitle intervals and a top-to-bottom playhead beside the table."""

    seekRequested = Signal(float)

    def __init__(self, table: QTableWidget, parent: QWidget | None = None):
        super().__init__(parent)
        self._table = table
        self._items: list[SubtitleItem] = []
        self._layout = TimelineLayout()
        self._intensity: dict[int, float] = {}
        self._position = 0.0
        self._duration = 0.0
        self._loaded = False
        self._scrubbing = False
        self.setFixedWidth(76)
        self.setToolTip("音频时间轴：点击或拖动定位；滚轮滚动字幕表格")
        self.setCursor(Qt.ArrowCursor)

    def set_items(self, items: list[SubtitleItem]) -> None:
        self._items = items
        self._rebuild_layout()
        self._recompute_intensity()

    def set_loaded(self, loaded: bool) -> None:
        self._loaded = loaded
        self.setCursor(Qt.PointingHandCursor if loaded else Qt.ArrowCursor)
        self._recompute_intensity()
        self.update()

    def set_frame(self, position: float, duration: float) -> None:
        duration_changed = abs(self._duration - duration) > 1e-9
        self._position = position
        self._duration = duration
        self._recompute_intensity()
        if duration_changed:
            self._rebuild_layout()
        else:
            self.update()

    def _rebuild_layout(self) -> None:
        self._layout = build_timeline_layout(self._items, self._duration)
        self.update()

    def _recompute_intensity(self) -> None:
        """Mirror the table highlighter: each interval fades with its subtitle."""
        intensities: dict[int, float] = {}
        if self._loaded and self._duration > 0:
            for row, item in enumerate(self._items):
                end = item_display_end(self._items, row, self._duration)
                intensities[row] = playback_intensity(item, self._position, end)
        self._intensity = intensities

    def _paint_duration(self) -> float:
        return timeline_duration(self._items, self._duration)

    def _track_rect(self) -> QRectF:
        header_height = self._table.horizontalHeader().height()
        top = float(header_height)
        height = max(1.0, self.height() - header_height - 3.0)
        return QRectF(8.0, top, 8.0, height)

    def _y_for_time(self, seconds: float) -> float:
        track = self._track_rect()
        duration = self._paint_duration()
        ratio = min(1.0, max(0.0, seconds / duration)) if duration > 0 else 0.0
        return track.top() + ratio * track.height()

    def _time_at_y(self, y: float) -> float:
        track = self._track_rect()
        ratio = min(1.0, max(0.0, (y - track.top()) / track.height()))
        return ratio * self._paint_duration()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        colors = surface_colors()
        painter.fillRect(self.rect(), QColor(colors["window"]))
        painter.setPen(QPen(QColor(colors["border"]), 1))
        painter.drawLine(0, 0, 0, self.height())

        track = self._track_rect()
        painter.setPen(QPen(QColor(colors["border"]), 1))
        painter.setBrush(QColor(colors["surface_alt"]))
        painter.drawRoundedRect(track, 3, 3)

        duration = self._paint_duration()
        lane_count = self._layout.lane_count
        blocks_left = track.right() + 4.0
        available_width = max(4.0, self.width() - blocks_left - 3.0)
        lane_width = available_width / lane_count
        painter.setClipRect(QRectF(blocks_left, track.top(), available_width, track.height()))
        for block in self._layout.blocks:
            if block.end < 0 or block.start > duration:
                continue
            top = self._y_for_time(max(0.0, block.start))
            bottom = self._y_for_time(min(duration, block.end))
            rect = QRectF(
                blocks_left + block.lane * lane_width + 0.7,
                top,
                max(1.0, lane_width - 1.4),
                max(2.0, bottom - top),
            )
            intensity = self._intensity.get(block.row, 0.0)
            color = QColor(block.color)
            fill = QColor(color)
            fill.setAlpha(round(46 + intensity * 134))
            border = QColor(color)
            border.setAlpha(round(80 + intensity * 175))
            painter.setBrush(fill)
            painter.setPen(QPen(border, 1.0 + intensity))
            painter.drawRoundedRect(rect, 1.5, 1.5)
        painter.setClipping(False)

        if self._loaded and self._duration > 0:
            y = self._y_for_time(self._position)
            playhead = QColor(themeColor())
            painter.setPen(QPen(playhead, 2))
            painter.drawLine(QPointF(3, y), QPointF(self.width() - 3, y))
            painter.setBrush(playhead)
            painter.setPen(Qt.NoPen)
            painter.drawPolygon(QPolygonF([
                QPointF(2, y - 4), QPointF(7, y), QPointF(2, y + 4),
            ]))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._loaded and self._duration > 0:
            self._scrubbing = True
            self.seekRequested.emit(self._time_at_y(event.position().y()))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._scrubbing and event.buttons() & Qt.LeftButton:
            self.seekRequested.emit(self._time_at_y(event.position().y()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._scrubbing:
            self._scrubbing = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:
        scrollbar = self._table.verticalScrollBar()
        steps = event.angleDelta().y() / 120.0
        delta = round(steps * scrollbar.singleStep() * 3)
        scrollbar.setValue(scrollbar.value() - delta)
        event.accept()
