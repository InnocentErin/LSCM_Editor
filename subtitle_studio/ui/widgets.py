"""Fluent widgets for rich subtitle cells, color selection and properties."""
from __future__ import annotations

import html

from PySide6.QtCore import QPoint, Qt, Signal, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QTextCharFormat, QTextDocument
from PySide6.QtWidgets import QFormLayout, QFrame, QGridLayout, QPushButton, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel, CardWidget, CheckBox, ColorDialog, ComboBox, DoubleSpinBox,
    FlowLayout, LineEdit, PushButton, ScrollArea, SpinBox, StrongBodyLabel,
    TableItemDelegate, TextEdit, ToolButton, isDarkTheme, themeColor,
)

from ..models.common import RichText, StyledRun, SubtitleItem
from ..services.validation import (
    ALIGNS, FONT_WEIGHTS, LAYER_RANGE, LETTER_SPACING_RANGE, ORDER_RANGE,
)
from .theme import surface_colors

RICH_ROLE = int(Qt.UserRole) + 1


def rich_to_html(value: RichText, base_color: str = "#FFFFFF") -> str:
    parts = []
    for run in value.runs:
        styles = [f"color:{run.color or base_color}"]
        if run.inline_size:
            styles.append(f"font-size:{run.inline_size}pt")
        text = html.escape(run.text).replace("\n", "<br>")
        if run.bold:
            text = f"<b>{text}</b>"
        if run.italic:
            text = f"<i>{text}</i>"
        parts.append(f"<span style=\"{';'.join(styles)}\">{text}</span>")
    return "".join(parts)


def panel_scroll_area(content: QWidget) -> ScrollArea:
    """Wrap panel content in a transparent, frameless vertical scroll area.

    Used by the right-hand panels so that when the window becomes too short to
    show every control, a vertical scrollbar appears instead of the layout
    squeezing the inputs together.
    """
    scroll = ScrollArea()
    scroll.setWidget(content)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    scroll.enableTransparentBackground()
    return scroll


class RichTextCellEditor(TextEdit):
    commitRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptRichText(False)
        self.setLineWrapMode(TextEdit.WidgetWidth)
        self.setFrameShape(QFrame.StyledPanel)
        self.base_color = "#FFFFFF"

    def set_rich_text(self, value: RichText, base_color: str) -> None:
        self.clear()
        self.base_color = base_color
        cursor = self.textCursor()
        for run in value.runs:
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(run.color or base_color))
            fmt.setFontWeight(QFont.Bold if run.bold else QFont.Normal)
            fmt.setFontItalic(run.italic)
            if run.inline_size:
                fmt.setFontPointSize(run.inline_size)
            cursor.insertText(run.text, fmt)

    def to_rich_text(self) -> RichText:
        runs: list[StyledRun] = []
        document = self.document()
        block = document.begin()
        block_index = 0
        while block.isValid():
            if block_index:
                runs.append(StyledRun("\n"))
            iterator = block.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                if fragment.isValid():
                    fmt = fragment.charFormat()
                    color = fmt.foreground().color().name().upper() if fmt.foreground().isOpaque() else None
                    runs.append(StyledRun(
                        fragment.text(), color, int(fmt.fontWeight()) >= int(QFont.Bold),
                        fmt.fontItalic(), int(fmt.fontPointSize()) if fmt.fontPointSize() > 0 else None,
                    ))
                iterator += 1
            block = block.next()
            block_index += 1
        return RichText(tuple(runs)).normalized()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.commitRequested.emit()


class SubtitleDelegate(TableItemDelegate):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._painting_rich_text = False

    def initStyleOption(self, option, index) -> None:
        super().initStyleOption(option, index)
        # Column 1 renders its own rich text; while painting it we suppress the
        # plain display text so the base delegate only draws the cell background.
        if index.column() == 1 and self._painting_rich_text:
            option.text = ""

    def createEditor(self, parent, option, index):
        if index.column() != 1:
            return super().createEditor(parent, option, index)
        editor = RichTextCellEditor(parent)
        editor.commitRequested.connect(lambda: self.commitData.emit(editor))
        return editor

    def setEditorData(self, editor, index) -> None:
        if index.column() == 1 and isinstance(editor, RichTextCellEditor):
            value = index.data(RICH_ROLE)
            item = index.model().data(index, RICH_ROLE + 1)
            editor.set_rich_text(value or RichText.from_plain(index.data() or ""), item or "#FFFFFF")
        else:
            super().setEditorData(editor, index)

    def setModelData(self, editor, model, index) -> None:
        if index.column() == 1 and isinstance(editor, RichTextCellEditor):
            model.setData(index, editor.to_rich_text(), RICH_ROLE)
            model.setData(index, editor.toPlainText(), Qt.EditRole)
        else:
            super().setModelData(editor, model, index)

    def paint(self, painter, option, index) -> None:
        if index.column() != 1:
            super().paint(painter, option, index)
            return
        # Reuse the parent delegate for the Fluent cell background (hover/
        # selection/alternate). QStyle.drawPrimitive(PE_PanelItemViewItem) on
        # the Fluent-styled TableWidget crashes natively (0xC0000005), so the
        # plain text is suppressed through initStyleOption() instead.
        self._painting_rich_text = True
        try:
            super().paint(painter, option, index)
        finally:
            self._painting_rich_text = False
        self.initStyleOption(option, index)
        rich = index.data(RICH_ROLE)
        base = index.data(RICH_ROLE + 1) or "#FFFFFF"
        document = QTextDocument()
        document.setDefaultFont(option.font)
        document.setTextWidth(max(20, option.rect.width() - 12))
        document.setHtml(rich_to_html(rich, base) if isinstance(rich, RichText) else html.escape(index.data() or ""))
        painter.save()
        painter.setClipRect(option.rect)
        painter.translate(option.rect.topLeft() + QPoint(6, 6))
        document.drawContents(painter)
        painter.restore()

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        if index.column() == 1:
            size.setHeight(max(size.height(), 46))
        return size


class ColorSwatchButton(ToolButton):
    """A Fluent color block with animated hover, focus and checked feedback."""

    def __init__(self, color: str, parent=None):
        super().__init__(parent)
        self.color = QColor(color)
        self.setCheckable(True)
        self.setFixedSize(34, 30)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(color)
        self.setAccessibleName(f"颜色 {color}")
        self._hover = 0.0
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(120)
        self._animation.valueChanged.connect(self._set_hover)

    def _set_hover(self, value) -> None:
        self._hover = float(value)
        self.update()

    def _animate_hover(self, target: float) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._hover)
        self._animation.setEndValue(target)
        self._animation.start()

    def enterEvent(self, event) -> None:
        self._animate_hover(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._animate_hover(0.0)
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(3, 3, -3, -3)
        fill = QColor(self.color)
        if self._hover:
            fill = fill.lighter(100 + round(self._hover * 12))
        painter.setPen(Qt.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 5, 5)
        border = themeColor() if self.isChecked() else QColor("#8A8A8A")
        painter.setPen(QPen(border, 2 if self.isChecked() or self.hasFocus() else 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(rect, 5, 5)
        if self.isChecked():
            painter.setPen(QPen(QColor("white" if isDarkTheme() else "#1B1B1B"), 1.5))
            painter.drawText(rect, Qt.AlignCenter, "✓")


def _display_char(char: str) -> str:
    """Human-readable glyph for a single character block."""
    if char == "\n":
        return "⏎"
    if char == " ":
        return "␣"
    if char == "\t":
        return "⇥"
    return char


def _readable_text_color(color: QColor) -> QColor:
    """Black or white foreground that stays legible on ``color``."""
    luminance = 0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()
    return QColor("#1B1B1B" if luminance > 150 else "#FFFFFF")


class CharacterBlockButton(QPushButton):
    """One checkable per-character block in the color panel.

    The block paints itself with the character's current color so that applying
    a color is immediately visible; the selection ring uses the global accent.
    """

    def __init__(self, char: str, color: str, index: int, parent=None):
        super().__init__(parent)
        self._char = _display_char(char)
        self._color = QColor(color)
        self._index = index
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(32, 30)
        self.setToolTip(f"第 {index + 1} 字：{char!r}")
        self.setAccessibleName(f"字块 {index + 1}")

    def set_color(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(3, 3, -3, -3)
        enabled = self.isEnabled()
        fill = QColor(self._color)
        if enabled and self.underMouse():
            fill = fill.lighter(112)
        painter.setPen(Qt.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 5, 5)
        if enabled:
            border = themeColor() if self.isChecked() else QColor(surface_colors()["border"])
        else:
            border = QColor(surface_colors()["disabled"])
        painter.setPen(QPen(border, 2 if self.isChecked() else 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(rect, 5, 5)
        text_color = _readable_text_color(fill) if enabled else QColor(surface_colors()["disabled"])
        painter.setPen(QPen(text_color, 1))
        painter.setFont(self.font())
        painter.drawText(rect, Qt.AlignCenter, self._char)


class CharacterBlockSelector(QWidget):
    """A wrapping flow of per-character blocks for the selected element."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._layout = FlowLayout(self, isTight=True)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(4)
        self._buttons: list[CharacterBlockButton] = []

    def set_characters(self, rich_text: RichText, base_color: str) -> None:
        for button in self._buttons:
            self._layout.removeWidget(button)
            button.deleteLater()
        self._buttons = []
        for index, (_char, run) in enumerate(rich_text.iter_characters()):
            button = CharacterBlockButton(_char, run.color or base_color, index, self)
            self._buttons.append(button)
            self._layout.addWidget(button)

    def selected_indices(self) -> list[int]:
        return [button._index for button in self._buttons if button.isChecked()]

    def select_blocks(self, indices) -> None:
        selected = set(indices)
        for button in self._buttons:
            button.setChecked(button._index in selected)


class ColorPanel(CardWidget):
    colorRequested = Signal(str, bool, object)

    COLORS = [
        "#FFFFFF", "#FFD166", "#FF8A80", "#FFB7B7", "#00FFD1", "#80D8FF",
        "#82B1FF", "#B9F6CA", "#69F0AE", "#FFFF8D", "#FFAB40", "#000000",
    ]

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(12)
        layout.addWidget(StrongBodyLabel("逐字颜色板"))
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 8, 0)
        content_layout.setSpacing(12)
        grid = QGridLayout()
        grid.setSpacing(8)
        self.swatches: list[ColorSwatchButton] = []
        for index, color in enumerate(self.COLORS):
            button = ColorSwatchButton(color)
            button.clicked.connect(lambda checked=False, value=color: self._request(value))
            self.swatches.append(button)
            grid.addWidget(button, index // 4, index % 4)
        content_layout.addLayout(grid)
        custom = PushButton("自定义颜色…")
        custom.clicked.connect(self._custom_color)
        content_layout.addWidget(custom)
        self.whole = CheckBox("应用到整行（关闭则改所选字块）")
        self.whole.setChecked(True)
        content_layout.addWidget(self.whole)
        content_layout.addWidget(BodyLabel("选择字块（可多选）"))
        self.blocks = CharacterBlockSelector()
        content_layout.addWidget(self.blocks)
        self.whole.toggled.connect(lambda checked: self.blocks.setEnabled(not checked))
        self.blocks.setEnabled(False)
        layout.addWidget(panel_scroll_area(content), 1)

    def set_item(self, item: SubtitleItem | None) -> None:
        self.setEnabled(item is not None)
        self.blocks.set_characters(item.rich_text if item else RichText.from_plain(""), item.color if item else "#FFFFFF")
        self.blocks.setEnabled(item is not None and not self.whole.isChecked())

    def _request(self, color: str) -> None:
        for swatch in self.swatches:
            swatch.setChecked(swatch.color.name().upper() == color.upper())
        self.colorRequested.emit(color, self.whole.isChecked(), self.blocks.selected_indices())

    def _custom_color(self) -> None:
        dialog = ColorDialog(QColor(self.COLORS[0]), "选择自定义颜色", self)
        if dialog.exec():
            color = dialog.color.name().upper()
            for swatch in self.swatches:
                swatch.setChecked(False)
            self._request(color)

    def select_blocks(self, indices) -> None:
        self.blocks.select_blocks(indices)


class PropertiesPanel(CardWidget):
    propertyChanged = Signal(str, object)

    def __init__(self):
        super().__init__()
        self._updating = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(12)
        layout.addWidget(StrongBodyLabel("显示属性"))
        content = QWidget()
        form = QFormLayout(content)
        form.setContentsMargins(0, 0, 8, 0)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(9)
        self.x = LineEdit()
        self.y = LineEdit()
        self.size = SpinBox()
        self.size.setRange(1, 500)
        self.align = ComboBox()
        self.align.addItems(sorted(ALIGNS))
        self.font_weight = ComboBox()
        self.font_weight.addItems(sorted(FONT_WEIGHTS))
        self.spacing = DoubleSpinBox()
        self.spacing.setRange(*LETTER_SPACING_RANGE)
        self.spacing.setDecimals(3)
        self.layer = SpinBox()
        self.layer.setRange(*LAYER_RANGE)
        self.order = SpinBox()
        self.order.setRange(*ORDER_RANGE)
        for label, widget in (
            ("X", self.x), ("Y", self.y), ("字号", self.size), ("对齐", self.align),
            ("字重", self.font_weight), ("字距", self.spacing), ("图层", self.layer), ("顺序", self.order),
        ):
            form.addRow(label, widget)
        layout.addWidget(panel_scroll_area(content), 1)
        self.x.editingFinished.connect(lambda: self._emit("x", self.x.text()))
        self.y.editingFinished.connect(lambda: self._emit("y", self.y.text()))
        self.size.editingFinished.connect(lambda: self._emit("size", self.size.value()))
        self.spacing.editingFinished.connect(lambda: self._emit("letter_spacing", self.spacing.value()))
        self.layer.editingFinished.connect(lambda: self._emit("layer", self.layer.value()))
        self.order.editingFinished.connect(lambda: self._emit("order", self.order.value()))
        self.align.currentTextChanged.connect(lambda value: self._emit("align", value))
        self.font_weight.currentTextChanged.connect(lambda value: self._emit("font_weight", value))

    def _emit(self, field: str, value) -> None:
        if not self._updating:
            self.propertyChanged.emit(field, value)

    def set_item(self, item: SubtitleItem | None) -> None:
        self._updating = True
        self.setEnabled(item is not None)
        if item:
            self.x.setText(str(item.x))
            self.y.setText(str(item.y))
            self.size.setValue(item.size)
            self.align.setCurrentText(item.align)
            self.font_weight.setCurrentText(item.font_weight)
            self.spacing.setValue(item.letter_spacing)
            self.layer.setValue(item.layer)
            self.order.setValue(item.order)
        self._updating = False
