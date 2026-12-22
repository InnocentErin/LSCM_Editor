"""Pure conversion operations; no filesystem or Qt dependencies."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

from ..models.common import SubtitleItem
from .validation import ValidationException, ValidationIssue, validate_items


@dataclass
class StoryboardOptions:
    default_duration: float = 2.0
    next_line_gap: float = 0.1
    fade_in: float = 0.0
    fade_out: float = 0.0
    single_y: float = -180.0
    upper_y: float = 140.0
    lower_y: float = -140.0


@dataclass
class ConversionResult:
    items: list[SubtitleItem]
    warnings: list[str] = field(default_factory=list)


# Source kinds that may be converted into a storyboard / chart document.
STORYBOARD_SOURCES = {"lrc", "srt", "ass", "chart"}
CHART_SOURCES = {"lrc", "srt", "ass", "storyboard"}
# Source kinds whose rows carry no inherent end time; their end times must be
# completed from the next line's start before storyboard export.
ENDLESS_SOURCES = {"lrc", "chart"}


def complete_times(items: list[SubtitleItem], options: StoryboardOptions) -> list[SubtitleItem]:
    """Complete missing end times using the next line's start (or a default)."""
    if options.default_duration <= 0:
        raise ValueError("默认字幕时长必须大于 0")
    if options.next_line_gap < 0:
        raise ValueError("下一行间隔不能为负数")
    result = copy.deepcopy(items)
    for index, item in enumerate(result):
        if item.end is not None:
            continue
        if index + 1 < len(result):
            candidate = result[index + 1].start - options.next_line_gap
            item.end = candidate if candidate > item.start else item.start + options.default_duration
        else:
            item.end = item.start + options.default_duration
        item.fade_in = options.fade_in
        item.fade_out = options.fade_out
    return result


# Kept for backward compatibility; older callers referenced the LRC-specific name.
complete_lrc_times = complete_times


def assign_storyboard_lanes(items: list[SubtitleItem], options: StoryboardOptions) -> tuple[list[SubtitleItem], int]:
    """Assign at most two vertical lanes to each connected overlap situation."""
    result = copy.deepcopy(items)
    order = sorted(range(len(result)), key=lambda index: (result[index].start, index))
    active: list[int] = []
    affected: set[int] = set()
    lane_by_index: dict[int, int] = {}
    overlap_count = 0
    for index in order:
        item = result[index]
        if item.end is None:
            raise ValueError("故事板转换前必须补全结束时间")
        active = [other for other in active if result[other].end > item.start + 1e-9]
        used = {lane_by_index[other] for other in active}
        lane = next((candidate for candidate in (0, 1) if candidate not in used), -1)
        if lane < 0:
            raise ValidationException([ValidationIssue(
                index, "start", "同一时刻出现三条及以上字幕，无法只使用上下两个对象；请先调整时间",
            )])
        lane_by_index[index] = lane
        if active:
            involved = active + [index]
            affected.update(involved)
            overlap_count += len(active)
        active.append(index)
    for index in range(len(result)):
        if result[index].y == -180:
            result[index].y = options.single_y
    for index in affected:
        result[index].y = options.upper_y if lane_by_index[index] == 0 else options.lower_y
    return result, overlap_count


def prepare_storyboard_items(
    items: list[SubtitleItem], source_kind: str, options: StoryboardOptions,
) -> ConversionResult:
    if source_kind in ENDLESS_SOURCES:
        result = complete_times(items, options)
    else:
        result = copy.deepcopy(items)
    for item in result:
        if source_kind not in ENDLESS_SOURCES:
            item.fade_in = options.fade_in
            item.fade_out = options.fade_out
    issues = validate_items(result, "storyboard")
    if issues:
        raise ValidationException(issues)
    result, overlap_count = assign_storyboard_lanes(result, options)
    warnings = [f"检测到 {overlap_count} 组重叠关系，已自动错开为上下文本对象"] if overlap_count else []
    return ConversionResult(result, warnings)


def prepare_chart_items(items: list[SubtitleItem]) -> list[SubtitleItem]:
    """Reduce editable rows to what a Cytus II message event can represent.

    A chart message stores only its start tick, rich text and whole-line colour,
    so every other field is reset to a neutral default and source metadata is
    dropped.  This makes the in-memory session match what saving the chart will
    write and what re-importing it would read back.
    """
    result: list[SubtitleItem] = []
    for item in items:
        stripped = copy.deepcopy(item)
        stripped.end = None
        stripped.fade_in = 0.0
        stripped.fade_out = 0.0
        stripped.x = 0
        stripped.y = -180
        stripped.size = 20  # matches formats.chart.chart_items on re-import
        stripped.align = "middleCenter"
        stripped.font_weight = "regular"
        stripped.letter_spacing = 0.0
        stripped.layer = 2
        stripped.order = 100
        stripped.extra = {}
        result.append(stripped)
    return result
