"""Main desktop window and all user-facing workflows."""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Sequence

from PySide6.QtCore import QEvent, QStandardPaths, Qt
from PySide6.QtGui import QAction, QBrush, QColor, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QComboBox, QFileDialog, QHeaderView,
    QHBoxLayout, QLineEdit, QMainWindow, QPlainTextEdit,
    QSizePolicy, QSplitter, QTableWidgetItem, QTextEdit, QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel, CardWidget, FluentIcon, PrimaryPushButton, PushButton,
    TransparentToolButton, isDarkTheme, themeColor,
)

from ..formats import load_document
from ..formats.ass import ass_items
from ..formats.chart import chart_items, items_to_chart, parse_chart
from ..formats.common import FormatError
from ..formats.lrc import lyric_items
from ..formats.srt import srt_items
from ..formats.storyboard import items_to_storyboard, parse_storyboard, storyboard_items
from ..models.ass import AssDocument
from ..models.chart import ChartDocument
from ..models.common import RichText, SubtitleItem
from ..models.lrc import LrcDocument
from ..models.srt import SrtDocument
from ..models.storyboard import StoryboardDocument
from ..services.calibration import GLOBAL_SCOPE, SELECTION_SCOPE, negative_time_issues, shift_times_in_place
from ..services.audio_timing import item_display_end, playback_intensity
from ..services.chart_text_repair import REPLACE_MODE, build_chart_text_repair_plan
from ..services.conversion import CHART_SOURCES, STORYBOARD_SOURCES, prepare_chart_items, prepare_storyboard_items
from ..services.persistence import save_session
from ..services.playback import AudioPlaybackService
from ..services.properties import (
    FIELD_LABELS, PropertyBundle, apply_bundle, collect_bundle, decode_bundle,
    encode_bundle,
)
from ..services.rows import duplicate_item, ensure_sorted, insert_above, insert_below, make_item, new_uid, reorder_item
from ..services.session import DocumentSession
from ..services.validation import ValidationException, ValidationIssue, chart_conflicts, validate_items
from .audio import AudioControls, AudioTimelineWidget
from .batch import apply_to_rows, select_rows, selected_rows, target_rows
from .dialogs import (
    ChartConversionErrorDialog,
    ChartOptionsDialog,
    ChartTextRepairPreviewDialog,
    ConflictDialog,
    DelayCalibrationDialog,
    PropertyCopyDialog,
    StoryboardOptionsDialog,
)
from .notifications import MessageCenter, MessageCenterDialog, ToastManager, show_message
from .table import SubtitleTableWidget
from .theme import SystemThemeController, fade_in, surface_colors
from .widgets import ColorPanel, PropertiesPanel, RICH_ROLE

COLUMNS = ["编号", "字幕/消息内容", "位置", "大小", "字距", "图层", "顺序", "起始时间", "淡入时间", "淡出时间", "结束时间"]
FIELD_COLUMNS = {
    1: "content", 2: "position", 3: "size",
    4: "letter_spacing", 5: "layer", 6: "order",
    7: "start", 8: "fade_in", 9: "fade_out", 10: "end",
}
COLUMN_TOOLTIPS = {
    "letter_spacing": "字距：文字之间的水平间距",
    "layer": "图层：0=默认，1=音符之下，2=所有元素之上",
    "order": "顺序：同图层内数值越大越靠上显示",
}
KIND_NAMES = {"lrc": "LRC 歌词", "srt": "SRT 字幕", "ass": "ASS 字幕", "chart": "谱面消息", "storyboard": "故事板文本"}


def parse_coordinate(value: str):
    value = value.strip()
    try:
        return float(value)
    except ValueError:
        return value


def parse_seconds(value: str, optional: bool = False) -> float | None:
    value = value.strip()
    if optional and value in {"", "—", "-"}:
        return None
    try:
        if ":" not in value:
            return float(value)
        parts = value.split(":")
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except ValueError:
        pass
    raise ValueError("时间请输入秒数（如 12.345）或 mm:ss.mmm")


def format_seconds(value: float | None) -> str:
    return "—" if value is None else f"{value:.3f}"


def format_letter_spacing(value: float) -> str:
    return f"{value:.3f}"


def parse_number(value: str, label: str, *, integer: bool) -> int | float:
    """Parse a numeric table cell value, rejecting non-numeric input cleanly."""
    value = value.strip()
    try:
        return int(value) if integer else float(value)
    except ValueError:
        kind = "整数" if integer else "数字"
        raise ValueError(f"{label}请输入{kind}")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.session: DocumentSession | None = None
        self._updating = False
        self._attr_bundle: PropertyBundle | None = None
        self._issue_cells: set[tuple[int, int]] = set()
        self._highlight_levels: dict[str, int] = {}
        self._screen_connected = False
        self.setWindowTitle("歌词字幕 · 事件故事板转换器")
        self.setObjectName("mainWindow")
        self.resize(1420, 850)
        self.setMinimumSize(1050, 680)
        self.messages = MessageCenter(self)
        self.toasts = ToastManager(self)
        self._message_dialog: MessageCenterDialog | None = None
        self.theme = SystemThemeController(self)
        self._build_actions()
        self._build_ui()
        self._apply_style()
        self.messages.messageLogged.connect(self.toasts.show)
        self.theme.changed.connect(self._theme_changed)
        self.theme.start()
        self.refresh_all()
        QApplication.instance().installEventFilter(self)
        self.messages.log("请导入 LRC、SRT、ASS、谱面 JSON 或故事板 JSON。编辑仅写入内存。")

    def _build_actions(self) -> None:
        self.open_action = QAction("导入文件", self)
        self.open_action.setShortcut(QKeySequence.Open)
        self.open_action.triggered.connect(self.import_file)
        self.undo_action = QAction("撤销", self)
        self.undo_action.setShortcut(QKeySequence.Undo)
        self.undo_action.triggered.connect(self.undo)
        self.redo_action = QAction("重做", self)
        self.redo_action.setShortcut(QKeySequence.Redo)
        self.redo_action.triggered.connect(self.redo)
        self.delay_action = QAction("延迟校准", self)
        self.delay_action.triggered.connect(lambda: self.calibrate_delay(GLOBAL_SCOPE))
        self.storyboard_action = QAction("转为故事板", self)
        self.storyboard_action.triggered.connect(self.convert_storyboard)
        self.chart_action = QAction("转为谱面", self)
        self.chart_action.triggered.connect(self.convert_chart)
        self.save_action = QAction("保存 / 另存为", self)
        self.save_action.setShortcut(QKeySequence.Save)
        self.save_action.triggered.connect(self.save)
        self.message_action = QAction("消息中心", self)
        self.message_action.triggered.connect(self.show_message_center)
        for action in (
            self.open_action, self.undo_action, self.redo_action, self.delay_action,
            self.storyboard_action, self.chart_action, self.save_action,
        ):
            self.addAction(action)

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("centralRoot")
        layout = QVBoxLayout(central)
        layout.setContentsMargins(18, 16, 18, 18)
        layout.setSpacing(12)

        command_card = CardWidget()
        command_layout = QHBoxLayout(command_card)
        command_layout.setContentsMargins(12, 10, 12, 10)
        command_layout.setSpacing(7)
        for action, icon in (
            (self.open_action, FluentIcon.FOLDER),
            (self.undo_action, FluentIcon.RETURN),
            (self.redo_action, FluentIcon.ROTATE),
            (self.delay_action, FluentIcon.SYNC),
            (self.storyboard_action, FluentIcon.DOCUMENT),
            (self.chart_action, FluentIcon.EDIT),
        ):
            command_layout.addWidget(self._action_button(action, icon))
        command_layout.addStretch(1)
        command_layout.addWidget(self._action_button(self.save_action, FluentIcon.SAVE, primary=True))
        self.info_button = TransparentToolButton(FluentIcon.INFO)
        self.info_button.setFixedSize(36, 36)
        self.info_button.setToolTip("消息中心")
        self.info_button.setAccessibleName("打开消息中心")
        self.info_button.clicked.connect(self.show_message_center)
        command_layout.addWidget(self.info_button)
        layout.addWidget(command_card)

        audio_card = CardWidget()
        audio_layout = QVBoxLayout(audio_card)
        audio_layout.setContentsMargins(14, 10, 14, 12)
        self.audio = AudioPlaybackService(self)
        screen = QGuiApplication.primaryScreen()
        self.audio.set_refresh_rate(screen.refreshRate() if screen else 60.0)
        self.audio_controls = AudioControls()
        audio_layout.addWidget(self.audio_controls)
        layout.addWidget(audio_card)
        self._connect_audio()

        source_card = CardWidget()
        source_layout = QHBoxLayout(source_card)
        source_layout.setContentsMargins(14, 9, 14, 9)
        self.source_label = BodyLabel("尚未导入文件")
        self.source_label.setObjectName("sourceBanner")
        self.source_label.setWordWrap(True)
        source_layout.addWidget(self.source_label, 1)
        layout.addWidget(source_card)
        self.table = SubtitleTableWidget(COLUMNS)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setMinimumSectionSize(70)
        widths = [96, 360, 150, 76, 80, 60, 80, 110, 110, 110, 110]
        for index, width in enumerate(widths):
            self.table.setColumnWidth(index, width)
        self.table.itemChanged.connect(self._item_changed)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.addRequested.connect(self._add_element)
        self.table.deleteRowsRequested.connect(self._delete_rows)
        self.table.copyRowRequested.connect(self._copy_row)
        self.table.copyAttributesRequested.connect(self._copy_attributes)
        self.table.pasteAttributesRequested.connect(self._paste_attributes)
        self.table.insertBelowRequested.connect(self._insert_below)
        self.table.insertAboveRequested.connect(self._insert_above)
        self.table.copyValueRequested.connect(self._copy_value)
        self.table.pasteValueRequested.connect(self._paste_value)
        self.table.seekRowRequested.connect(self._seek_row)
        self.table.delayCalibrationRequested.connect(self.calibrate_delay)
        self.table.setStartAtPlayheadRequested.connect(
            lambda rows: self._set_time_at_playhead(rows, "start")
        )
        self.table.setEndAtPlayheadRequested.connect(
            lambda rows: self._set_time_at_playhead(rows, "end")
        )

        self.timeline = AudioTimelineWidget(self.table)
        self.timeline.seekRequested.connect(self.audio.seek)
        self.audio.positionFrame.connect(self.timeline.set_frame)
        self.audio.loadedChanged.connect(self.timeline.set_loaded)
        self.audio.loadedChanged.connect(self.table.set_audio_available)
        table_area = QWidget()
        table_layout = QHBoxLayout(table_area)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(0)
        table_layout.addWidget(self.table, 1)
        table_layout.addWidget(self.timeline)

        self.colors = ColorPanel()
        self.colors.colorRequested.connect(self.apply_color)
        self.properties = PropertiesPanel()
        self.properties.propertyChanged.connect(self.apply_property)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(12)
        right_layout.addWidget(self.colors)
        right_layout.addWidget(self.properties)
        right_layout.addStretch(1)
        right.setMinimumWidth(300)
        right.setMaximumWidth(350)
        self.workspace = QSplitter()
        self.workspace.setChildrenCollapsible(False)
        self.workspace.setHandleWidth(10)
        self.workspace.addWidget(table_area)
        self.workspace.addWidget(right)
        self.workspace.setStretchFactor(0, 1)
        layout.addWidget(self.workspace, 1)
        self.setCentralWidget(central)
        self._selection_changed()

    def _action_button(self, action: QAction, icon, primary: bool = False):
        button_type = PrimaryPushButton if primary else PushButton
        button = button_type(icon, action.text())
        button.setToolTip(action.text())
        button.clicked.connect(action.trigger)
        button.setEnabled(action.isEnabled())
        action.changed.connect(lambda: button.setEnabled(action.isEnabled()))
        return button

    def show_message_center(self) -> None:
        if self._message_dialog is None:
            self._message_dialog = MessageCenterDialog(self.messages, self)
        self._message_dialog.show()
        self._message_dialog.raise_()
        self._message_dialog.activateWindow()

    def _theme_changed(self, *_args) -> None:
        self._apply_style()
        self.audio_controls.refresh_theme()
        self.timeline.update()
        self.table.viewport().update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.toasts.reposition(animated=False)

    def _connect_audio(self) -> None:
        controls = self.audio_controls
        controls.importRequested.connect(self.import_audio)
        controls.playRequested.connect(self.audio.play)
        controls.pauseRequested.connect(self.audio.pause)
        controls.returnRequested.connect(self.audio.pause_and_return)
        controls.stopRequested.connect(self.audio.stop)
        controls.replayRequested.connect(self.audio.replay)
        controls.seekRequested.connect(self.audio.seek)

        self.audio.positionFrame.connect(controls.set_frame)
        self.audio.positionFrame.connect(self._update_playback_highlights)
        self.audio.playingChanged.connect(controls.set_playing)
        self.audio.loadedChanged.connect(controls.set_loaded)
        self.audio.sourceChanged.connect(controls.set_source)
        self.audio.errorOccurred.connect(
            lambda message: self.show_error("音频加载失败", message)
        )

    def import_audio(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "导入打轴音频",
            "",
            "音频文件 (*.mp3 *.wav *.ogg *.flac *.m4a *.aac *.wma);;所有文件 (*)",
        )
        if not path:
            return
        self.audio.load(path)
        self.messages.log(f"已加载打轴音频：{Path(path).name}；音频不会写入字幕文档。")

    def _seek_row(self, row: int) -> None:
        if not self.session or not (0 <= row < len(self.session.items)):
            return
        self.audio.seek(self.session.items[row].start)

    def _set_time_at_playhead(self, rows, field: str) -> None:
        if not self.session or not self.audio.has_audio or field not in {"start", "end"}:
            return
        rows = sorted({row for row in rows if 0 <= row < len(self.session.items)})
        if not rows:
            return
        value = round(self.audio.position, 3)
        uids = [self.session.items[row].uid for row in rows]
        description = "在此处设置开始时间" if field == "start" else "在此处设置结束时间"

        def mutation(items):
            for row in rows:
                setattr(items[row], field, value)
            if field == "start":
                ensure_sorted(items)

        try:
            self.session.apply(description, mutation)
        except ValidationException as exc:
            self._reject_edit(rows[0], field, exc.issues, rows)
            return
        new_rows = self._rows_of_uids(uids)
        self.refresh_all(new_rows)
        self._log_batch(new_rows, f"{description}（{format_seconds(value)} 秒）")

    def _update_playback_highlights(self, position: float, duration: float = 0.0) -> None:
        items = self.session.items if self.session else []
        active_levels: dict[str, int] = {}
        was_updating = self._updating
        self._updating = True
        try:
            for row, item in enumerate(items):
                if self.audio.has_audio and duration > 0:
                    intensity = playback_intensity(
                        item, position, item_display_end(items, row, duration)
                    )
                    level = round(intensity * 255)
                else:
                    level = 0
                active_levels[item.uid] = level
                if self._highlight_levels.get(item.uid) == level:
                    continue
                brush = QBrush() if level == 0 else QBrush(self._highlight_color(row, level))
                for column in range(self.table.columnCount()):
                    if (row, column) in self._issue_cells:
                        continue
                    cell = self.table.item(row, column)
                    if cell is not None:
                        cell.setBackground(brush)
            self._highlight_levels = active_levels
        finally:
            self._updating = was_updating

    @staticmethod
    def _highlight_color(row: int, level: int) -> QColor:
        colors = surface_colors()
        base = QColor(colors["surface_alt"] if row % 2 == 0 else colors["surface"])
        active = QColor("#D9A441")
        opacity = level / 255.0 * 0.68
        return QColor(
            round(base.red() * (1.0 - opacity) + active.red() * opacity),
            round(base.green() * (1.0 - opacity) + active.green() * opacity),
            round(base.blue() * (1.0 - opacity) + active.blue() * opacity),
        )

    def showEvent(self, event) -> None:
        super().showEvent(event)
        handle = self.windowHandle()
        if handle is not None and handle.screen() is not None:
            self.audio.set_refresh_rate(handle.screen().refreshRate())
            if not self._screen_connected:
                handle.screenChanged.connect(self._screen_changed)
                self._screen_connected = True

    def _screen_changed(self, screen) -> None:
        if screen is not None:
            self.audio.set_refresh_rate(screen.refreshRate())

    def eventFilter(self, watched, event) -> bool:
        if (
            event.type() == QEvent.KeyPress
            and event.key() == Qt.Key_Space
            and event.modifiers() == Qt.NoModifier
            and self.isActiveWindow()
            and QApplication.activeModalWidget() is None
        ):
            focus = QApplication.focusWidget()
            if isinstance(focus, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QComboBox)):
                return False
            if not event.isAutoRepeat():
                self.audio.toggle_pause_return()
            return True
        return super().eventFilter(watched, event)

    def _apply_style(self) -> None:
        colors = surface_colors()
        self.setStyleSheet(f"""
            QMainWindow#mainWindow, QWidget#centralRoot {{
                background:{colors['window']}; color:{colors['text']};
                font-family:'Microsoft YaHei UI'; font-size:13px;
            }}
            QSplitter::handle {{ background:transparent; }}
            BodyLabel#sourceBanner {{ color:{colors['text']}; background:transparent; }}
            ToolButton[active="true"] {{
                border:1px solid {colors['accent']};
                background:{colors['surface_alt']};
            }}
            ToolButton[active="true"]:hover {{
                border:1px solid {colors['accent']};
                background:{colors['surface']};
            }}
        """)

    def _confirm_discard(self) -> bool:
        if not self.session or not self.session.dirty:
            return True
        return show_message(
            self, "存在未保存修改", "当前内存修改尚未保存，继续会丢失这些修改。是否继续？", confirm=True,
        )

    def import_file(self) -> None:
        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "导入歌词、字幕或目标文件", "", "支持的文件 (*.lrc *.srt *.ass *.json);;LRC (*.lrc);;SRT (*.srt);;ASS (*.ass);;JSON (*.json)",
        )
        if not path:
            return
        try:
            document = load_document(path)
            if isinstance(document, LrcDocument):
                kind, items = "lrc", lyric_items(document)
            elif isinstance(document, SrtDocument):
                kind, items = "srt", srt_items(document)
            elif isinstance(document, AssDocument):
                kind, items = "ass", ass_items(document)
            elif isinstance(document, ChartDocument):
                kind, items = "chart", chart_items(document)
            elif isinstance(document, StoryboardDocument):
                kind, items = "storyboard", storyboard_items(document)
            else:
                raise FormatError("未知文档类型")
            self.session = DocumentSession(kind, document, items, Path(path))
            self.refresh_all(animate=True)
            self.messages.log(f"已导入 {Path(path).name}，共 {len(items)} 条可编辑字幕/消息。")
            for warning in document.warnings:
                self.messages.log(warning, "注意")
            issues = validate_items(self.session.items, kind)
            if issues:
                self._highlight_issues(issues)
                self.messages.log(f"导入内容有 {len(issues)} 处冲突，请修正后保存。", "错误")
        except (OSError, FormatError, ValueError) as exc:
            self.show_error("导入失败", str(exc))

    def refresh_all(self, selected_rows: int | Sequence[int] | None = None, animate: bool = False) -> None:
        self._updating = True
        self._issue_cells.clear()
        self._highlight_levels = {}
        for row in range(self.table.rowCount()):
            for column in range(self.table.columnCount()):
                widget = self.table.cellWidget(row, column)
                if widget is not None:
                    self.table.removeCellWidget(row, column)
                    widget.deleteLater()
        self.table.setRowCount(0)
        items = self.session.items if self.session else []
        self.timeline.set_items(items)
        self.table.set_item_count(len(items))
        self.table.setRowCount(len(items) + 1)
        for row, item in enumerate(items):
            values = [
                "", item.text, f"{item.x}, {item.y}", str(item.size),
                format_letter_spacing(item.letter_spacing), str(item.layer), str(item.order),
                format_seconds(item.start), format_seconds(item.fade_in),
                format_seconds(item.fade_out), format_seconds(item.end),
            ]
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                if column == 0:
                    cell.setFlags(cell.flags() & ~Qt.ItemIsEditable)
                if column == 1:
                    cell.setData(RICH_ROLE, item.rich_text)
                    cell.setData(RICH_ROLE + 1, item.color)
                field = FIELD_COLUMNS.get(column)
                if field in {"start", "fade_in", "fade_out", "end"}:
                    cell.setToolTip("界面统一使用秒；谱面保存时自动换算 Tick")
                elif field in COLUMN_TOOLTIPS:
                    cell.setToolTip(COLUMN_TOOLTIPS[field])
                self.table.setItem(row, column, cell)
            self.table.set_number_widget(
                row, row + 1,
                on_delete=lambda r=row: self._delete_rows([r]),
                on_copy=lambda r=row: self._copy_row(r),
            )
        self._build_add_row(len(items))
        if items:
            if selected_rows is None:
                rows = [0]
            elif isinstance(selected_rows, int):
                rows = [selected_rows]
            else:
                rows = list(selected_rows)
            rows = [min(max(0, row), len(items) - 1) for row in rows]
            select_rows(self.table, rows)
        self._updating = False
        self._update_status()
        self._selection_changed()
        self._update_playback_highlights(self.audio.position, self.audio.duration)
        if animate:
            fade_in(self.workspace)

    def _build_add_row(self, row: int) -> None:
        number = QTableWidgetItem("")
        number.setFlags(Qt.ItemIsEnabled)
        self.table.setItem(row, 0, number)
        self.table.set_add_widget(row, on_add=self._add_element)
        for column in range(1, len(COLUMNS)):
            cell = QTableWidgetItem("")
            cell.setFlags(Qt.ItemIsEnabled)
            cell.setForeground(QColor(surface_colors()["disabled"]))
            self.table.setItem(row, column, cell)

    def _update_status(self) -> None:
        enabled = self.session is not None
        self.storyboard_action.setEnabled(enabled and self.session.kind in STORYBOARD_SOURCES)
        self.chart_action.setEnabled(enabled and self.session.kind in CHART_SOURCES)
        self.save_action.setEnabled(enabled and self.session.kind in {"chart", "storyboard"})
        self.delay_action.setEnabled(enabled)
        self.undo_action.setEnabled(enabled and self.session.can_undo)
        self.redo_action.setEnabled(enabled and self.session.can_redo)
        if not self.session:
            self.source_label.setText("尚未导入文件")
            self.setWindowTitle("歌词字幕 · 事件故事板转换器")
            return
        path = str(self.session.source_path or "新建转换结果")
        dirty = " · 未保存" if self.session.dirty else " · 已保存"
        self.source_label.setText(f"{KIND_NAMES[self.session.kind]}  |  {path}  |  {len(self.session.items)} 条{dirty}")
        self.setWindowTitle(f"{'*' if self.session.dirty else ''}歌词字幕 · 事件故事板转换器")

    def _selection_changed(self) -> None:
        item = self.current_item()
        self.colors.set_item(item)
        self.properties.set_item(item)

    def current_item(self) -> SubtitleItem | None:
        if not self.session or not self.session.items:
            return None
        row = self.table.currentRow()
        return self.session.items[row] if 0 <= row < len(self.session.items) else None

    def _item_changed(self, cell: QTableWidgetItem) -> None:
        if self._updating or not self.session or cell.column() not in FIELD_COLUMNS:
            return
        column = cell.column()
        field = FIELD_COLUMNS[column]
        rows = target_rows(self.table, len(self.session.items))
        anchor = cell.row()
        try:
            if column == 1:
                text = cell.text()
                rich = cell.data(RICH_ROLE)
                if text != self.session.items[anchor].text:
                    def row_mutation(items, row):
                        items[row].rich_text = items[row].rich_text.with_text(text)
                else:
                    rows = [anchor]
                    target_rich = rich if isinstance(rich, RichText) else self.session.items[anchor].rich_text.with_text(text)
                    def row_mutation(items, row):
                        items[row].rich_text = target_rich
                description = "编辑字幕正文"
            elif column == 2:
                x, y = cell.text().split(",", 1)
                coordinates = (parse_coordinate(x), parse_coordinate(y))
                def row_mutation(items, row):
                    items[row].x = coordinates[0]
                    items[row].y = coordinates[1]
                description = "编辑位置"
            elif column == 3:
                size = int(cell.text())
                def row_mutation(items, row):
                    items[row].size = size
                description = "编辑字号"
            elif column in (4, 5, 6):
                value = parse_number(cell.text(), COLUMNS[column], integer=field != "letter_spacing")
                def row_mutation(items, row):
                    setattr(items[row], field, value)
                description = f"编辑{COLUMNS[column]}"
            elif column == 7:
                value = parse_seconds(cell.text())
                edited_uids = [self.session.items[row].uid for row in rows]
                def start_mutation(items):
                    for row in rows:
                        items[row].start = value
                    if len(rows) == 1:
                        reorder_item(items, rows[0])
                    else:
                        ensure_sorted(items)
                description = f"编辑{COLUMNS[column]}"
                self.session.apply(description, start_mutation)
                new_rows = self._rows_of_uids(edited_uids)
                self.refresh_all(new_rows)
                if len(new_rows) == 1:
                    self.messages.log(f"第 {new_rows[0] + 1} 条：{description}已写入内存，编号已按时间重新排序。")
                else:
                    self.messages.log(f"批量（{len(new_rows)} 条）：{description}已写入内存，编号已按时间重新排序。")
                return
            else:
                value = parse_seconds(cell.text(), optional=field == "end")
                def row_mutation(items, row):
                    setattr(items[row], field, value)
                description = f"编辑{COLUMNS[column]}"
            apply_to_rows(self.session, description, rows, row_mutation)
            self.refresh_all(rows)
            self._log_batch(rows, description)
        except ValidationException as exc:
            self._reject_edit(anchor, field, exc.issues, rows)
        except (ValueError, TypeError) as exc:
            issue = ValidationIssue(anchor, field, f"第 {anchor + 1} 条：{exc}")
            self._reject_edit(anchor, field, [issue], rows)

    def _rows_of_uids(self, uids: Sequence[str]) -> list[int]:
        mapping = {item.uid: index for index, item in enumerate(self.session.items)}
        return [mapping[uid] for uid in uids if uid in mapping]

    def _reject_edit(self, row: int, field: str, issues: list[ValidationIssue], selected_rows: Sequence[int] | None = None) -> None:
        self.refresh_all(selected_rows if selected_rows is not None else row)
        self._highlight_issues(issues or [ValidationIssue(row, field, "修改无效")])
        message = "\n".join(issue.message for issue in issues)
        self.messages.log(f"修改已撤回：{message}", "错误")
        show_message(self, "修改存在冲突", f"本次修改未写入内存，原值已恢复。\n\n{message}")

    def _log_batch(self, rows: Sequence[int], subject: str) -> None:
        if len(rows) > 1:
            self.messages.log(f"批量（{len(rows)} 条）：{subject}已写入内存。")
        else:
            self.messages.log(f"第 {rows[0] + 1} 条：{subject}已写入内存。")

    def _highlight_issues(self, issues: list[ValidationIssue]) -> None:
        field_columns = {value: key for key, value in FIELD_COLUMNS.items()}
        for issue in issues:
            column = field_columns.get(issue.field, 1)
            cell = self.table.item(issue.row, column)
            if cell:
                self._issue_cells.add((issue.row, column))
                cell.setBackground(QColor("#6B2734"))
                cell.setForeground(QColor("#FFFFFF"))
                cell.setToolTip(issue.message)
        if issues:
            self.table.selectRow(issues[0].row)

    def apply_color(self, color: str, whole: bool, characters: Sequence[int]) -> None:
        if not self.session:
            return
        try:
            if whole:
                rows = target_rows(self.table, len(self.session.items))
                if not rows:
                    return

                def row_mutation(items, row):
                    item = items[row]
                    item.rich_text = item.rich_text.with_color(0, len(item.rich_text), color)
                    item.color = color

                apply_to_rows(self.session, "修改整行颜色", rows, row_mutation)
                self.refresh_all(rows)
                self._log_batch(rows, "整行颜色")
                return

            item = self.current_item()
            if item is None:
                return
            row = self.table.currentRow()
            indices = sorted({index for index in characters if 0 <= index < len(item.rich_text)})
            if not indices:
                self.messages.log("请先选择要着色的字块，再点击颜色。", "注意")
                return

            def mutation(items):
                items[row].rich_text = items[row].rich_text.with_colors_at(indices, color)

            self.session.apply("修改字块颜色", mutation)
            self.refresh_all(row)
            self.colors.select_blocks(indices)
            if len(indices) == 1:
                self.messages.log(f"第 {row + 1} 条：第 {indices[0] + 1} 字颜色已写入内存。")
            else:
                self.messages.log(f"第 {row + 1} 条：{len(indices)} 个字块颜色已写入内存。")
        except (ValidationException, ValueError) as exc:
            self.show_error("颜色修改失败", str(exc))

    def apply_property(self, field: str, value) -> None:
        if not self.session:
            return
        rows = target_rows(self.table, len(self.session.items))
        if not rows:
            return
        if field in {"x", "y"}:
            value = parse_coordinate(str(value))
        try:
            apply_to_rows(self.session, f"修改属性 {field}", rows, lambda items, row: setattr(items[row], field, value))
            self.refresh_all(rows)
            self._log_batch(rows, "显示属性")
        except ValidationException as exc:
            self._reject_edit(rows[0], "position" if field in {"x", "y"} else "size", exc.issues, rows)

    # -- element add / delete / duplicate --------------------------------------
    def _apply_structural(self, description: str, mutation) -> bool:
        try:
            self.session.apply(description, mutation)
            return True
        except ValidationException as exc:
            message = "\n".join(issue.message for issue in exc.issues)
            self.messages.log(f"{description}未写入：{message}", "错误")
            show_message(self, "修改存在冲突", f"{description}未写入内存，原状态已保留。\n\n{message}")
            return False

    def _delete_rows(self, rows) -> None:
        if not self.session:
            return
        rows = sorted({r for r in rows if 0 <= r < len(self.session.items)})
        if not rows:
            return
        def mutation(items):
            for row in reversed(rows):
                del items[row]
        if not self._apply_structural("删除元素", mutation):
            return
        self.refresh_all(min(rows))
        if len(rows) == 1:
            self.messages.log(f"已删除第 {rows[0] + 1} 条元素，可撤销。")
        else:
            self.messages.log(f"已删除 {len(rows)} 条元素，可撤销。")

    def _copy_row(self, row) -> None:
        if not self.session or not (0 <= row < len(self.session.items)):
            return
        def mutation(items):
            new_item = duplicate_item(items[row], new_uid(self.session.kind, items))
            insert_below(items, row, new_item)
        if not self._apply_structural("复制元素", mutation):
            return
        self.refresh_all(row + 1)
        self.messages.log(f"已复制第 {row + 1} 条到其下方，可撤销。")

    def _insert_below(self, row) -> None:
        self._insert_near(row, below=True)

    def _insert_above(self, row) -> None:
        self._insert_near(row, below=False)

    def _insert_near(self, row: int, below: bool) -> None:
        if not self.session or not (0 <= row < len(self.session.items)):
            return
        def mutation(items):
            new_item = duplicate_item(items[row], new_uid(self.session.kind, items))
            if below:
                insert_below(items, row, new_item)
            else:
                insert_above(items, row, new_item)
        if not self._apply_structural("新建元素", mutation):
            return
        new_row = row + 1 if below else row
        self.refresh_all(new_row)
        direction = "下方" if below else "上方"
        self.messages.log(f"已在第 {row + 1} 条{direction}新建元素，可撤销。")
        self._focus_content(new_row)

    def _add_element(self) -> None:
        if not self.session:
            self.messages.log("请先导入文件后再添加元素。", "注意")
            return
        def mutation(items):
            inherit = items[-1] if items else None
            items.append(make_item(self.session.kind, items, inherit))
        if not self._apply_structural("添加元素", mutation):
            return
        new_row = len(self.session.items) - 1
        self.refresh_all(new_row)
        self.messages.log(f"已添加第 {new_row + 1} 条新元素，可撤销。")

    def _focus_content(self, row: int) -> None:
        if not (0 <= row < len(self.session.items)):
            return
        select_rows(self.table, [row])
        self.table.setCurrentCell(row, 1)
        item = self.table.item(row, 1)
        if item is not None:
            self.table.editItem(item)

    # -- attribute / value copy & paste ---------------------------------------
    def _copy_attributes(self, row: int) -> None:
        if not self.session or not (0 <= row < len(self.session.items)):
            return
        dialog = PropertyCopyDialog(self)
        if not dialog.exec():
            return
        fields = dialog.selected_fields()
        if not fields:
            self.messages.log("未选择任何属性，未复制。", "注意")
            return
        self._attr_bundle = collect_bundle(self.session.items[row], fields)
        QApplication.clipboard().setText(encode_bundle(self._attr_bundle))
        labels = "、".join(FIELD_LABELS[field] for field in fields)
        self.messages.log(f"已复制第 {row + 1} 条的属性：{labels}。")

    def _paste_attributes(self, rows) -> None:
        if not self.session:
            return
        bundle = self._attr_bundle
        if bundle is None or not bundle.fields:
            self.messages.log("尚未复制属性，请先按 Ctrl+Shift+C 复制属性。", "注意")
            show_message(self, "粘贴属性", "尚未复制任何属性。\n请先选中一个元素并按 Ctrl+Shift+C 复制属性。")
            return
        rows = sorted({r for r in rows if 0 <= r < len(self.session.items)})
        if not rows:
            return
        uids = [self.session.items[r].uid for r in rows]
        def mutation(items):
            for row in rows:
                apply_bundle(items[row], bundle)
            ensure_sorted(items)
        if not self._apply_structural("粘贴属性", mutation):
            return
        new_rows = self._rows_of_uids(uids)
        self.refresh_all(new_rows)
        labels = "、".join(FIELD_LABELS[field] for field in bundle.names)
        if len(new_rows) == 1:
            self.messages.log(f"已将属性（{labels}）粘贴到第 {new_rows[0] + 1} 条。")
        else:
            self.messages.log(f"已将属性（{labels}）粘贴到 {len(new_rows)} 条元素。")

    def _copy_value(self, row: int, column: int) -> None:
        if not self.session or not (0 <= row < len(self.session.items)):
            return
        if column == 0 or column not in FIELD_COLUMNS:
            return
        cell = self.table.item(row, column)
        if cell is None:
            return
        QApplication.clipboard().setText(cell.text())
        self.messages.log(f"已复制第 {row + 1} 条“{COLUMNS[column]}”的值。")

    def _paste_value(self, row: int, column: int) -> None:
        if not self.session or not (0 <= row < len(self.session.items)):
            return
        if column == 0 or column not in FIELD_COLUMNS:
            return
        text = QApplication.clipboard().text()
        bundle = decode_bundle(text)
        if bundle is not None:
            self._attr_bundle = bundle
            self._paste_attributes([row])
            return
        cell = self.table.item(row, column)
        if cell is None:
            return
        cell.setText(text)

    def convert_storyboard(self) -> None:
        if not self.session or self.session.kind not in STORYBOARD_SOURCES:
            return
        dialog = StoryboardOptionsDialog(self.session.kind, self)
        if not dialog.exec():
            return
        try:
            template = parse_storyboard(dialog.template.path.text()) if dialog.template.path.text().strip() else None
            prepared = prepare_storyboard_items(self.session.items, self.session.kind, dialog.options())
            document = items_to_storyboard(prepared.items, template)
            self.session.convert("storyboard", document, prepared.items, "转换为故事板")
            self.refresh_all(animate=True)
            self.messages.log("已转换为故事板内存文档；尚未写入硬盘。")
            for warning in prepared.warnings:
                self.messages.log(warning, "注意")
        except (OSError, FormatError, ValidationException, ValueError) as exc:
            self.show_error("故事板转换失败", str(exc))

    def convert_chart(self) -> None:
        if not self.session or self.session.kind not in CHART_SOURCES:
            return
        dialog = ChartOptionsDialog(self)
        if not dialog.exec():
            return
        candidates = copy.deepcopy(self.session.items)
        while True:
            conflicts = chart_conflicts(candidates)
            if not conflicts:
                break
            first, second = conflicts[0]
            resolver = ConflictDialog(candidates[first], candidates[second], first, second, len(conflicts), self)
            if not resolver.exec():
                self.messages.log("谱面转换已取消，内存数据未改变。")
                return
            first_start, second_start = resolver.starts()
            self._move_start(candidates[first], first_start)
            self._move_start(candidates[second], second_start)
        while True:
            try:
                issues = validate_items(candidates, "chart")
                if issues:
                    raise ValidationException(issues)
                template = parse_chart(dialog.template.path.text()) if dialog.template.path.text().strip() else None
                document = items_to_chart(candidates, template)
                stripped = prepare_chart_items(candidates)
                self.session.convert("chart", document, stripped, "转换为谱面消息")
                self.refresh_all(animate=True)
                self.messages.log("已转换为谱面消息；仅保留起始时间、文字内容和颜色，其余信息已丢弃，文件尚未保存。", "注意")
                break
            except ValidationException as exc:
                repaired = self._confirm_chart_text_repair(candidates, str(exc))
                if repaired is None:
                    return
                candidates = repaired
            except (OSError, FormatError, ValueError) as exc:
                self.show_error("谱面转换失败", str(exc))
                return

    def _confirm_chart_text_repair(self, candidates: list[SubtitleItem], message: str) -> list[SubtitleItem] | None:
        """Return a user-confirmed candidate, or ``None`` on error/cancellation.

        Both dialogues operate on detached candidates. The live session remains
        untouched until the next validation pass reaches ``session.convert``.
        """
        replacement_plan = build_chart_text_repair_plan(candidates, REPLACE_MODE)
        if not replacement_plan.changes:
            self.show_error("谱面转换失败", message)
            return None

        self.messages.log(message, "错误")
        error_dialog = ChartConversionErrorDialog(message, self)
        if not error_dialog.exec() or error_dialog.selected_mode is None:
            self.messages.log("谱面转换已取消，内存数据未改变。")
            return None

        plan = (
            replacement_plan
            if error_dialog.selected_mode == REPLACE_MODE
            else build_chart_text_repair_plan(candidates, error_dialog.selected_mode)
        )
        preview = ChartTextRepairPreviewDialog(plan, self)
        if not preview.exec():
            self.messages.log("谱面转换已取消，内存数据未改变。")
            return None
        return plan.items

    @staticmethod
    def _move_start(item: SubtitleItem, start: float) -> None:
        duration = item.end - item.start if item.end is not None else None
        item.start = start
        if duration is not None:
            item.end = start + duration

    def calibrate_delay(self, scope: str = GLOBAL_SCOPE) -> None:
        if not self.session:
            return
        selected = [row for row in selected_rows(self.table) if 0 <= row < len(self.session.items)]

        def validate(offset, mode):
            indices = selected if mode == SELECTION_SCOPE else None
            return negative_time_issues(self.session.items, offset, indices)

        dialog = DelayCalibrationDialog(validate, self, has_selection=bool(selected), default_scope=scope)
        if not dialog.exec():
            return
        try:
            self._apply_delay(dialog.value(), dialog.mode(), selected)
        except ValidationException as exc:
            self.show_error("延迟校准失败", str(exc))

    def _apply_delay(self, offset: float, mode: str, rows: Sequence[int]) -> None:
        """Shift all items or a selected subset by ``offset``, as one undo step."""
        if abs(offset) < 1e-9:
            self.messages.log("延迟为 0，时间未变化。", "注意")
            return
        if mode == SELECTION_SCOPE:
            rows = sorted({row for row in rows if 0 <= row < len(self.session.items)})
            if not rows:
                return
            uids = [self.session.items[row].uid for row in rows]

            def mutation(items):
                shift_times_in_place(items, offset, rows)
                ensure_sorted(items)

            self.session.apply("选中字幕延迟校准", mutation)
            new_rows = self._rows_of_uids(uids)
            self.refresh_all(new_rows)
            self.messages.log(f"已校准 {len(rows)} 条选中字幕延迟 {offset:+.3f} 秒，编号已按时间重新排序。")
        else:
            self.session.apply("延迟校准", lambda items: shift_times_in_place(items, offset))
            self.refresh_all()
            self.messages.log(f"已全局校准延迟 {offset:+.3f} 秒，所有字幕的起始与结束时间同步平移。")

    def save(self) -> None:
        if not self.session or self.session.kind not in {"chart", "storyboard"}:
            return
        issues = validate_items(self.session.items, self.session.kind)
        if issues:
            self._highlight_issues(issues)
            self.show_error("保存前检查未通过", "请先修正高亮单元格：\n" + "\n".join(issue.message for issue in issues))
            return
        suffix = "_storyboard.json" if self.session.kind == "storyboard" else "_chart.json"
        if self.session.source_path and self.session.source_path.suffix.lower() == ".json":
            suggested = str(self.session.source_path)
        else:
            base = self.session.source_path.stem if self.session.source_path else "subtitle"
            if self.session.source_path:
                parent = self.session.source_path.parent
            else:
                documents = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
                parent = Path(documents) if documents else Path.home()
            suggested = str(parent / (base + suffix))
        path, _ = QFileDialog.getSaveFileName(self, "保存转换结果", suggested, "JSON 文件 (*.json)")
        if not path:
            return
        if Path(path).suffix.lower() != ".json":
            path += ".json"
        target_name = "自定义文字事件" if self.session.kind == "chart" else "可编辑文本对象"
        confirmed = show_message(
            self, "确认写入硬盘",
            f"将写入 {Path(path).name}。文件中的{target_name}会按当前表格替换，其他已识别及扩展元素保留。\n\n是否保存？",
            confirm=True,
        )
        if not confirmed:
            return
        try:
            save_session(self.session, path)
            self.refresh_all()
            self.messages.log(f"已保存到 {path}")
        except (OSError, ValueError, FormatError) as exc:
            self.show_error("保存失败", str(exc))

    def undo(self) -> None:
        if self.session:
            description = self.session.undo()
            if description:
                self.refresh_all(animate=True)
                self.messages.log(f"已撤销：{description}")

    def redo(self) -> None:
        if self.session:
            self.session.redo()
            self.refresh_all(animate=True)
            self.messages.log("已重做一步。")

    def show_error(self, title: str, message: str) -> None:
        self.messages.log(message, "错误")
        show_message(self, title, message)

    def closeEvent(self, event) -> None:
        if self._confirm_discard():
            QApplication.instance().removeEventFilter(self)
            self.theme.stop()
            self.toasts.clear()
            if self._message_dialog is not None:
                self._message_dialog.hide()
            self.audio.shutdown()
            event.accept()
        else:
            event.ignore()
