"""Semantic validation and conflict detection performed before memory writes."""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Iterable

from ..models.common import SubtitleItem, normalize_color

FORBIDDEN_CHARACTERS = {"<", ">", "/", "\x00"}
_COORDINATE = re.compile(
    r"^(?:stageX|stageY|noteX|noteY|noteZ|cameraX|cameraY):-?(?:\d+(?:\.\d+)?|\.\d+)$"
)
ALIGNS = {
    "upperLeft", "upperCenter", "upperRight", "middleLeft", "middleCenter",
    "middleRight", "lowerLeft", "lowerCenter", "lowerRight",
}
FONT_WEIGHTS = {"regular", "extraLight", "bold", "extraBold"}
# Value ranges shared by the right-hand properties panel and the editable table
# columns, so both entry points reject exactly the same invalid values.
LETTER_SPACING_RANGE = (-1000.0, 1000.0)
LAYER_RANGE = (0, 2)
ORDER_RANGE = (-100000, 100000)


@dataclass(frozen=True)
class ValidationIssue:
    row: int
    field: str
    message: str


class ValidationException(ValueError):
    def __init__(self, issues: list[ValidationIssue]):
        self.issues = issues
        super().__init__("\n".join(issue.message for issue in issues))


def validate_coordinate(value, field: str, row: int) -> list[ValidationIssue]:
    if isinstance(value, bool):
        return [ValidationIssue(row, field, "位置必须是数字或坐标换算表达式")]
    if isinstance(value, (int, float)):
        return [] if math.isfinite(value) else [ValidationIssue(row, field, "位置必须是有限数字")]
    if isinstance(value, str) and _COORDINATE.fullmatch(value.strip()):
        return []
    return [ValidationIssue(row, field, "位置格式应为数字，或 noteY:-0.05 这类坐标表达式")]


def validate_item(item: SubtitleItem, row: int, kind: str) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    text = item.text
    for char in FORBIDDEN_CHARACTERS:
        if char in text:
            label = "NUL" if char == "\x00" else char
            issues.append(ValidationIssue(row, "content", f"正文不能包含 {label!r}；颜色标签由程序自动生成"))
            break
    for char in text:
        if ord(char) < 32 and char not in "\n\t":
            issues.append(ValidationIssue(row, "content", "正文不能包含控制字符"))
            break
    if kind == "chart" and "," in text:
        issues.append(ValidationIssue(row, "content", "谱面消息正文不能包含英文半角逗号，请改用中文逗号，"))
    try:
        normalize_color(item.color)
    except ValueError as exc:
        issues.append(ValidationIssue(row, "content", str(exc)))
    issues.extend(validate_coordinate(item.x, "position", row))
    issues.extend(validate_coordinate(item.y, "position", row))
    if not isinstance(item.size, int) or isinstance(item.size, bool) or not 1 <= item.size <= 500:
        issues.append(ValidationIssue(row, "size", "字号必须是 1–500 的整数"))
    if not math.isfinite(item.start) or item.start < 0:
        issues.append(ValidationIssue(row, "start", "起始时间必须是大于等于 0 的有限秒数"))
    for value, field, label in ((item.fade_in, "fade_in", "淡入"), (item.fade_out, "fade_out", "淡出")):
        if not math.isfinite(value) or value < 0:
            issues.append(ValidationIssue(row, field, f"{label}时间必须是大于等于 0 的有限秒数"))
    if item.end is not None:
        if not math.isfinite(item.end) or item.end <= item.start:
            issues.append(ValidationIssue(row, "end", "结束时间必须晚于起始时间"))
        elif item.fade_in + item.fade_out > item.end - item.start + 1e-9:
            issues.append(ValidationIssue(row, "fade_in", "淡入与淡出区间不能重叠，请缩短时间或延长字幕"))
    elif kind == "storyboard":
        issues.append(ValidationIssue(row, "end", "故事板字幕必须设置结束时间"))
    if item.align not in ALIGNS:
        issues.append(ValidationIssue(row, "position", "无效的文本对齐方式"))
    if item.font_weight not in FONT_WEIGHTS:
        issues.append(ValidationIssue(row, "size", "无效的字重"))
    if (
        not math.isfinite(item.letter_spacing)
        or not LETTER_SPACING_RANGE[0] <= item.letter_spacing <= LETTER_SPACING_RANGE[1]
    ):
        issues.append(ValidationIssue(
            row, "letter_spacing",
            f"字距必须是 {LETTER_SPACING_RANGE[0]:g}–{LETTER_SPACING_RANGE[1]:g} 的有限数字",
        ))
    if (
        not isinstance(item.layer, int) or isinstance(item.layer, bool)
        or not LAYER_RANGE[0] <= item.layer <= LAYER_RANGE[1]
    ):
        issues.append(ValidationIssue(row, "layer", f"图层必须是 {LAYER_RANGE[0]}–{LAYER_RANGE[1]} 的整数"))
    if (
        not isinstance(item.order, int) or isinstance(item.order, bool)
        or not ORDER_RANGE[0] <= item.order <= ORDER_RANGE[1]
    ):
        issues.append(ValidationIssue(row, "order", f"顺序必须是 {ORDER_RANGE[0]}–{ORDER_RANGE[1]} 的整数"))
    return issues


def intervals_overlap(first: SubtitleItem, second: SubtitleItem) -> bool:
    if abs(first.start - second.start) < 1e-9:
        return True
    if first.end is not None and second.end is not None:
        return max(first.start, second.start) < min(first.end, second.end) - 1e-9
    return False


def chart_conflicts(items: list[SubtitleItem]) -> list[tuple[int, int]]:
    conflicts = []
    for first in range(len(items)):
        for second in range(first + 1, len(items)):
            if intervals_overlap(items[first], items[second]):
                conflicts.append((first, second))
    return conflicts


def validate_items(items: Iterable[SubtitleItem], kind: str) -> list[ValidationIssue]:
    values = list(items)
    issues = [issue for row, item in enumerate(values) for issue in validate_item(item, row, kind)]
    if kind == "chart":
        for first, second in chart_conflicts(values):
            issues.append(ValidationIssue(
                second, "start",
                f"第 {first + 1} 与第 {second + 1} 条消息时间冲突；谱面不能同时播放多条字幕",
            ))
    return issues
