"""Delay calibration: shift subtitle start/end times uniformly.

Delay calibration is a pure, reusable operation with no Qt or filesystem
dependency. It moves the *absolute* times (``start`` and ``end``) of editable
subtitles by the same number of seconds, while leaving relative durations such
as ``fade_in`` / ``fade_out`` untouched. A negative offset moves subtitles
earlier, so callers must guard against producing negative times.

Two scopes share the same primitives: :data:`GLOBAL_SCOPE` shifts every
subtitle, while :data:`SELECTION_SCOPE` shifts only the rows named by an
optional ``indices`` list passed to each function.
"""
from __future__ import annotations

import copy
from typing import Iterable, Optional

from ..models.common import SubtitleItem
from .validation import ValidationIssue

GLOBAL_SCOPE = "global"
SELECTION_SCOPE = "selection"


def _resolve_indices(items: list[SubtitleItem], indices: Optional[Iterable[int]]) -> list[int]:
    """Rows to shift: every row when ``indices`` is ``None``, else the given rows."""
    if indices is None:
        return list(range(len(items)))
    return [row for row in indices if 0 <= row < len(items)]


def shift_times_in_place(
    items: list[SubtitleItem], offset: float, indices: Optional[Iterable[int]] = None
) -> None:
    """Shift ``start`` and ``end`` of each item by ``offset`` seconds in place.

    Every item moves by default; pass ``indices`` to move only those rows.
    """
    for row in _resolve_indices(items, indices):
        item = items[row]
        item.start += offset
        if item.end is not None:
            item.end += offset


def shifted_times(
    items: list[SubtitleItem], offset: float, indices: Optional[Iterable[int]] = None
) -> list[SubtitleItem]:
    """Return a deep copy of ``items`` with times shifted by ``offset`` seconds."""
    result = copy.deepcopy(items)
    shift_times_in_place(result, offset, indices)
    return result


def negative_time_issues(
    items: list[SubtitleItem], offset: float, indices: Optional[Iterable[int]] = None
) -> list[ValidationIssue]:
    """Issues where applying ``offset`` would make ``start`` or ``end`` negative.

    Zero (or positive) results are allowed; only strictly negative times are
    reported. Items without an end time only contribute a start-time check.
    ``indices`` limits the check to the given rows (default: every row).
    """
    issues: list[ValidationIssue] = []
    for row in _resolve_indices(items, indices):
        item = items[row]
        start = item.start + offset
        if start < 0:
            issues.append(ValidationIssue(
                row, "start", f"第 {row + 1} 条：起始时间偏移后为 {start:.3f} 秒，不能为负值",
            ))
        if item.end is not None:
            end = item.end + offset
            if end < 0:
                issues.append(ValidationIssue(
                    row, "end", f"第 {row + 1} 条：结束时间偏移后为 {end:.3f} 秒，不能为负值",
                ))
    return issues
