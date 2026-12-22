"""Fluent conversion, conflict-resolution and calibration dialogs."""
from __future__ import annotations

from typing import Callable

from PySide6.QtWidgets import QDialog, QFileDialog, QFormLayout, QHBoxLayout, QVBoxLayout
from qfluentwidgets import (
    BodyLabel, CardWidget, CheckBox, DoubleSpinBox, LineEdit, PrimaryPushButton,
    PushButton, RadioButton, StrongBodyLabel, qconfig,
)

from ..models.common import SubtitleItem
from ..services.calibration import GLOBAL_SCOPE, SELECTION_SCOPE
from ..services.conversion import ENDLESS_SOURCES, StoryboardOptions
from ..services.properties import COPYABLE_FIELDS, FIELD_LABELS
from ..services.validation import ValidationIssue
from .notifications import show_message
from .theme import apply_dialog_surface


class FluentDialog(QDialog):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        apply_dialog_surface(self)
        qconfig.themeChangedFinished.connect(lambda: apply_dialog_surface(self))


def _add_buttons(layout: QVBoxLayout, accept, reject, accept_text: str = "确定") -> None:
    row = QHBoxLayout()
    row.addStretch(1)
    cancel = PushButton("取消")
    cancel.setMinimumWidth(96)
    cancel.clicked.connect(reject)
    confirm = PrimaryPushButton(accept_text)
    confirm.setMinimumWidth(96)
    confirm.clicked.connect(accept)
    row.addWidget(cancel)
    row.addWidget(confirm)
    layout.addLayout(row)


class TemplatePicker(CardWidget):
    def __init__(self, title: str):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.addWidget(StrongBodyLabel(title))
        row = QHBoxLayout()
        self.path = LineEdit()
        self.path.setPlaceholderText("留空则新建；选择文件可保留其他谱面/故事板元素")
        browse = PushButton("浏览…")
        browse.clicked.connect(self._browse)
        row.addWidget(self.path, 1)
        row.addWidget(browse)
        layout.addLayout(row)

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择 JSON 模板", "", "JSON 文件 (*.json)")
        if path:
            self.path.setText(path)


class StoryboardOptionsDialog(FluentDialog):
    def __init__(self, source_kind: str, parent=None):
        super().__init__("转换到故事板", parent)
        self.resize(560, 390)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 18)
        layout.setSpacing(14)
        self.template = TemplatePicker("目标故事板模板（可选）")
        layout.addWidget(self.template)
        form = QFormLayout()
        form.setVerticalSpacing(10)
        self.duration = self._spin(0.1, 3600, 2.0, 3, " 秒")
        self.gap = self._spin(0, 10, 0.1, 3, " 秒")
        self.fade_in = self._spin(0, 60, 0.0, 3, " 秒")
        self.fade_out = self._spin(0, 60, 0.0, 3, " 秒")
        if source_kind in ENDLESS_SOURCES:
            form.addRow("最后一行默认时长", self.duration)
            form.addRow("下一行开始前留空", self.gap)
            note = (
                "LRC 会先用下一行时间补全结束时间；转换后仍可在表格逐行微调。"
                if source_kind == "lrc"
                else "谱面消息没有结束时间，将按下一行开始时间补全，最后一行使用默认时长。"
            )
        else:
            note = "SRT/ASS 保留原有首尾时间；重叠字幕将自动拆成上下两个文本对象。"
        form.addRow("统一淡入时长", self.fade_in)
        form.addRow("统一淡出时长", self.fade_out)
        layout.addLayout(form)
        explanation = BodyLabel(note)
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        layout.addStretch(1)
        _add_buttons(layout, self._accept, self.reject)

    @staticmethod
    def _spin(minimum, maximum, value, decimals, suffix):
        spin = DoubleSpinBox()
        spin.setRange(minimum, maximum)
        spin.setValue(value)
        spin.setDecimals(decimals)
        spin.setSuffix(suffix)
        return spin

    def _accept(self) -> None:
        self.accept()

    def options(self) -> StoryboardOptions:
        return StoryboardOptions(
            default_duration=self.duration.value(), next_line_gap=self.gap.value(),
            fade_in=self.fade_in.value(), fade_out=self.fade_out.value(),
        )


class ChartOptionsDialog(FluentDialog):
    def __init__(self, parent=None):
        super().__init__("转换到谱面消息", parent)
        self.resize(610, 300)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 18)
        layout.setSpacing(14)
        self.template = TemplatePicker("目标谱面模板（可选）")
        layout.addWidget(self.template)
        warning = BodyLabel(
            "转为谱面文件后只会保留起始时间、文字内容和颜色，其余信息"
            "（结束时间、淡入/淡出、位置、大小、对齐、字重、字距、图层、顺序）都会丢失，"
            "且以后无法恢复。重叠字幕会在下一步逐组确认。"
        )
        warning.setWordWrap(True)
        layout.addWidget(warning)
        layout.addStretch(1)
        _add_buttons(layout, self.accept, self.reject)


class DelayCalibrationDialog(FluentDialog):
    """Collect a delay offset for all subtitles or only the selected ones.

    The two scopes are mutually exclusive radio options.  ``has_selection``
    controls whether the selected-subtitles option is selectable: without any
    table selection it stays disabled.  ``default_scope`` preselects the radio
    matching the requested scope, falling back to global when the selection
    option is unavailable.  The injected ``validate(offset, scope)`` callback
    rejects offsets that would make a shifted time negative.
    """

    def __init__(
        self,
        validate: Callable[[float, str], list[ValidationIssue]],
        parent=None,
        has_selection: bool = False,
        default_scope: str = GLOBAL_SCOPE,
    ):
        super().__init__("延迟校准", parent)
        self._validate = validate
        self.resize(470, 320)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 18)
        layout.setSpacing(14)

        layout.addWidget(BodyLabel("校准范围："))
        self.global_radio = RadioButton("全局延迟调整", self)
        self.selection_radio = RadioButton("选中字幕延迟调整", self)
        self.selection_radio.setEnabled(has_selection)
        if default_scope == SELECTION_SCOPE and has_selection:
            self.selection_radio.setChecked(True)
        else:
            self.global_radio.setChecked(True)
        scope_row = QHBoxLayout()
        scope_row.addWidget(self.global_radio)
        scope_row.addSpacing(18)
        scope_row.addWidget(self.selection_radio)
        scope_row.addStretch(1)
        layout.addLayout(scope_row)
        self.global_radio.toggled.connect(self._update_note)
        self.selection_radio.toggled.connect(self._update_note)

        form = QFormLayout()
        self.offset = DoubleSpinBox()
        self.offset.setRange(-1000000, 1000000)
        self.offset.setDecimals(3)
        self.offset.setSingleStep(0.1)
        self.offset.setValue(0.0)
        self.offset.setSuffix(" 秒")
        form.addRow("延迟时长", self.offset)
        layout.addLayout(form)

        self.note = BodyLabel("")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        layout.addStretch(1)
        _add_buttons(layout, self._accept, self.reject)
        self._update_note()

    def value(self) -> float:
        return self.offset.value()

    def mode(self) -> str:
        return SELECTION_SCOPE if self.selection_radio.isChecked() else GLOBAL_SCOPE

    def _update_note(self, *_args) -> None:
        if self.mode() == SELECTION_SCOPE:
            self.note.setText(
                "正数让选中字幕延后，负数提前；仅同步平移选中字幕的起始与结束时间。\n"
                "校准后选中字幕的起始、结束时间都不能为负，否则本次修改不生效。"
            )
        else:
            self.note.setText(
                "正数让所有字幕延后，负数提前；会同步平移每条字幕的起始与结束时间。\n"
                "校准后所有起始、结束时间都不能为负，否则本次修改不生效。"
            )

    def _accept(self) -> None:
        issues = self._validate(self.value(), self.mode())
        if issues:
            message = "\n".join(issue.message for issue in issues)
            show_message(self, "延迟校准未通过", f"以下条目校准后时间为负，未应用更改：\n\n{message}")
            return
        self.accept()


class PropertyCopyDialog(FluentDialog):
    """Select which element properties to copy (never the row number)."""

    def __init__(self, parent=None):
        super().__init__("复制属性", parent)
        self.resize(390, 540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 18)
        layout.setSpacing(10)
        layout.addWidget(BodyLabel("选择要复制的属性（编号除外）："))
        self._checks: dict[str, CheckBox] = {}
        for field in COPYABLE_FIELDS:
            check = CheckBox(FIELD_LABELS[field])
            check.setChecked(True)
            self._checks[field] = check
            layout.addWidget(check)
        layout.addStretch(1)
        _add_buttons(layout, self.accept, self.reject)

    def selected_fields(self) -> list[str]:
        return [field for field in COPYABLE_FIELDS if self._checks[field].isChecked()]


class ConflictDialog(FluentDialog):
    def __init__(self, first: SubtitleItem, second: SubtitleItem, first_index: int, second_index: int, remaining: int, parent=None):
        super().__init__("解决谱面消息时间冲突", parent)
        self.resize(610, 350)
        self.first = first
        self.second = second
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 18)
        layout.setSpacing(14)
        heading = BodyLabel(f"第 {first_index + 1} 条与第 {second_index + 1} 条重叠；当前还有 {remaining} 组冲突。请分别确认新的起始时间。")
        heading.setWordWrap(True)
        layout.addWidget(heading)
        form = QFormLayout()
        self.first_start = self._spin(first.start)
        self.second_start = self._spin(second.start)
        form.addRow(f"第 {first_index + 1} 条：{first.text[:28]}", self.first_start)
        form.addRow(f"第 {second_index + 1} 条：{second.text[:28]}", self.second_start)
        layout.addLayout(form)
        automatic = PushButton("将后一条移到前一条结束后")
        automatic.clicked.connect(self._stagger)
        layout.addWidget(automatic)
        note = BodyLabel("两条字幕都会保留原有持续时长；若仍与其他字幕冲突，会继续逐项确认。")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)
        _add_buttons(layout, self._validate, self.reject)

    @staticmethod
    def _spin(value):
        spin = DoubleSpinBox()
        spin.setRange(0, 1000000)
        spin.setDecimals(3)
        spin.setSingleStep(0.1)
        spin.setValue(value)
        spin.setSuffix(" 秒")
        return spin

    def _stagger(self) -> None:
        end = self.first.end if self.first.end is not None else self.first.start + 1
        self.second_start.setValue(end + 0.001)

    def _validate(self) -> None:
        if abs(self.first_start.value() - self.second_start.value()) < 1e-9:
            show_message(self, "仍有冲突", "两条消息不能具有相同起始时间。")
            return
        self.accept()

    def starts(self) -> tuple[float, float]:
        return self.first_start.value(), self.second_start.value()
