"""Table widget with per-row actions, a trailing add-row, context menu and shortcuts.

The widget only emits intents; data mutations stay in :class:`MainWindow` so
they go through the session's undo/validation path.  Row indices in every
signal refer to *real* element rows (``0 <= row < item_count``); the trailing
add-row is never a valid target.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QWidget
from qfluentwidgets import Action, BodyLabel, FluentIcon, RoundMenu, TableWidget, TransparentToolButton

from ..services.calibration import GLOBAL_SCOPE, SELECTION_SCOPE
from .batch import selected_rows
from .theme import animations_enabled
from .widgets import SubtitleDelegate


class _NumberLabel(BodyLabel):
    doubleClicked = Signal()

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.doubleClicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class _RowActions(QWidget):
    """Number label plus delete/copy buttons shown in the first column."""

    deleteRequested = Signal()
    copyRequested = Signal()
    seekRequested = Signal()

    def __init__(self, number: int, parent: QWidget | None = None):
        super().__init__(parent)
        self.setStyleSheet("background:transparent;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)
        label = _NumberLabel(str(number))
        label.setAlignment(Qt.AlignCenter)
        label.setMinimumWidth(20)
        label.setToolTip("双击定位到该字幕的开始时间")
        label.setStyleSheet("background:transparent;")
        label.doubleClicked.connect(self.seekRequested.emit)
        layout.addWidget(label, 1)
        copy_button = self._button(FluentIcon.COPY, "复制该元素到下方")
        copy_button.clicked.connect(self.copyRequested.emit)
        delete_button = self._button(FluentIcon.DELETE, "删除该元素（Del）")
        delete_button.clicked.connect(self.deleteRequested.emit)
        layout.addWidget(copy_button)
        layout.addWidget(delete_button)

    @staticmethod
    def _button(icon, tooltip: str) -> TransparentToolButton:
        button = TransparentToolButton(icon)
        button.setFixedSize(24, 24)
        button.setCursor(Qt.PointingHandCursor)
        button.setToolTip(tooltip)
        return button


class _AddButton(QWidget):
    addRequested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setStyleSheet("background:transparent;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        button = TransparentToolButton(FluentIcon.ADD)
        button.setFixedSize(30, 26)
        button.setCursor(Qt.PointingHandCursor)
        button.setToolTip("添加新元素")
        button.clicked.connect(self.addRequested.emit)
        layout.addWidget(button, 0, Qt.AlignCenter)


class SubtitleTableWidget(TableWidget):
    addRequested = Signal()
    deleteRowsRequested = Signal(list)
    copyRowRequested = Signal(int)
    copyAttributesRequested = Signal(int)
    pasteAttributesRequested = Signal(list)
    insertBelowRequested = Signal(int)
    insertAboveRequested = Signal(int)
    copyValueRequested = Signal(int, int)
    pasteValueRequested = Signal(int, int)
    seekRowRequested = Signal(int)
    setStartAtPlayheadRequested = Signal(list)
    setEndAtPlayheadRequested = Signal(list)
    delayCalibrationRequested = Signal(str)

    def __init__(self, columns: list[str], parent: QWidget | None = None):
        super().__init__(parent)
        self.setRowCount(0)
        self.setColumnCount(len(columns))
        self._item_count = 0
        self._audio_available = False
        self.scrollDelagate.useAni = animations_enabled()
        self.setHorizontalHeaderLabels(columns)
        self.setItemDelegate(SubtitleDelegate(self))
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setAlternatingRowColors(True)
        self.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.SelectedClicked)
        self.verticalHeader().setVisible(False)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        self.cellDoubleClicked.connect(self._number_double_clicked)

    def set_audio_available(self, available: bool) -> None:
        self._audio_available = available

    def set_item_count(self, count: int) -> None:
        self._item_count = count

    @property
    def item_count(self) -> int:
        return self._item_count

    # -- context menu ---------------------------------------------------------
    def _show_context_menu(self, pos) -> None:
        row = self.indexAt(pos).row()
        valid = 0 <= row < self._item_count
        current_row = self.currentRow() if valid else row
        rows = [r for r in selected_rows(self) if 0 <= r < self._item_count]
        column = self.currentColumn()

        copy_attr = Action(FluentIcon.COPY, "复制属性", shortcut="Ctrl+Shift+C")
        paste_attr = Action(FluentIcon.PASTE, "粘贴属性", shortcut="Ctrl+Shift+V")
        copy_value = Action(FluentIcon.COPY, "复制", shortcut="Ctrl+C")
        paste_value = Action(FluentIcon.PASTE, "粘贴", shortcut="Ctrl+V")
        below = Action(FluentIcon.DOWN, "在下方新建元素", shortcut="Ctrl+Shift+Q")
        above = Action(FluentIcon.UP, "在上方新建元素", shortcut="Ctrl+Shift+E")
        delete = Action(FluentIcon.DELETE, "删除", shortcut="Del")
        set_start = Action(FluentIcon.PLAY, "在此处设置开始时间")
        set_end = Action(FluentIcon.PLAY, "在此处设置结束时间")
        delay_global = Action(FluentIcon.SYNC, "全局延迟调整")
        delay_selection = Action(FluentIcon.SYNC, "选中字幕延迟调整")

        copy_attr.triggered.connect(lambda: self.copyAttributesRequested.emit(current_row))
        paste_attr.triggered.connect(lambda: self.pasteAttributesRequested.emit(rows))
        copy_value.triggered.connect(lambda: self.copyValueRequested.emit(current_row, column))
        paste_value.triggered.connect(lambda: self.pasteValueRequested.emit(current_row, column))
        below.triggered.connect(lambda: self.insertBelowRequested.emit(current_row))
        above.triggered.connect(lambda: self.insertAboveRequested.emit(current_row))
        delete.triggered.connect(lambda: self.deleteRowsRequested.emit(rows))
        set_start.triggered.connect(lambda: self.setStartAtPlayheadRequested.emit(rows))
        set_end.triggered.connect(lambda: self.setEndAtPlayheadRequested.emit(rows))
        delay_global.triggered.connect(lambda: self.delayCalibrationRequested.emit(GLOBAL_SCOPE))
        delay_selection.triggered.connect(lambda: self.delayCalibrationRequested.emit(SELECTION_SCOPE))

        for action in (copy_attr, paste_attr, copy_value, paste_value, below, above, delete):
            action.setEnabled(valid)
        for action in (set_start, set_end):
            action.setEnabled(valid and self._audio_available)
        delay_global.setEnabled(self._item_count > 0)
        delay_selection.setEnabled(bool(rows))

        menu = RoundMenu(parent=self)
        menu.addAction(copy_attr)
        menu.addAction(paste_attr)
        menu.addSeparator()
        menu.addAction(copy_value)
        menu.addAction(paste_value)
        menu.addSeparator()
        menu.addAction(below)
        menu.addAction(above)
        menu.addSeparator()
        menu.addAction(delete)
        menu.addSeparator()
        menu.addAction(delay_global)
        menu.addAction(delay_selection)
        menu.addSeparator()
        menu.addAction(set_start)
        menu.addAction(set_end)
        menu.exec(self.viewport().mapToGlobal(pos))

    def _number_double_clicked(self, row: int, column: int) -> None:
        if column == 0 and 0 <= row < self._item_count:
            self.seekRowRequested.emit(row)
    def keyPressEvent(self, event) -> None:
        modifiers = event.modifiers()
        key = event.key()
        ctrl = bool(modifiers & Qt.ControlModifier)
        shift = bool(modifiers & Qt.ShiftModifier)
        row = self.currentRow()
        rows = [r for r in selected_rows(self) if 0 <= r < self._item_count]

        if key == Qt.Key_Delete and not ctrl and not shift:
            if rows:
                self.deleteRowsRequested.emit(rows)
                event.accept()
                return
        elif ctrl and shift:
            if key == Qt.Key_C and 0 <= row < self._item_count:
                self.copyAttributesRequested.emit(row)
                event.accept()
                return
            if key == Qt.Key_V and rows:
                self.pasteAttributesRequested.emit(rows)
                event.accept()
                return
            if key == Qt.Key_Q and 0 <= row < self._item_count:
                self.insertBelowRequested.emit(row)
                event.accept()
                return
            if key == Qt.Key_E and 0 <= row < self._item_count:
                self.insertAboveRequested.emit(row)
                event.accept()
                return
        elif ctrl and not shift:
            if key == Qt.Key_C and 0 <= row < self._item_count:
                self.copyValueRequested.emit(row, self.currentColumn())
                event.accept()
                return
            if key == Qt.Key_V and 0 <= row < self._item_count:
                self.pasteValueRequested.emit(row, self.currentColumn())
                event.accept()
                return
        super().keyPressEvent(event)

    # -- cell controls --------------------------------------------------------
    def set_number_widget(self, row: int, number: int, on_delete, on_copy) -> None:
        widget = _RowActions(number, self)
        widget.deleteRequested.connect(on_delete)
        widget.copyRequested.connect(on_copy)
        widget.seekRequested.connect(lambda: self.seekRowRequested.emit(row))
        self.setCellWidget(row, 0, widget)

    def set_add_widget(self, row: int, on_add) -> None:
        widget = _AddButton(self)
        widget.addRequested.connect(on_add)
        self.setCellWidget(row, 0, widget)
