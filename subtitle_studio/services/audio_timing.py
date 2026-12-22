"""Pure timing calculations for audio-assisted subtitle editing.

This module deliberately has no Qt or audio-device dependency.  The UI consumes
these small value objects and functions, while tests can verify timing behavior
without creating a media player.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Sequence

from ..models.common import SubtitleItem

MIN_FRAME_SECONDS = 1.0 / 60.0
_EPSILON = 1e-9


@dataclass(frozen=True)
class TimelineBlock:
    """A display-only subtitle interval assigned to one overlap lane."""

    row: int
    start: float
    end: float
    color: str
    lane: int = 0


@dataclass(frozen=True)
class TimelineLayout:
    blocks: tuple[TimelineBlock, ...] = ()
    lane_count: int = 1


def item_display_end(
    items: Sequence[SubtitleItem],
    index: int,
    audio_duration: float = 0.0,
) -> float:
    """Return an interval end for painting without modifying the source item.

    Chart messages do not store an end time.  They use the next distinct start
    time, then the audio duration, and finally one nominal frame as fallbacks.
    """
    item = items[index]
    if item.end is not None and item.end > item.start:
        return item.end
    for following in items[index + 1:]:
        if following.start > item.start + _EPSILON:
            return following.start
    if math.isfinite(audio_duration) and audio_duration > item.start:
        return audio_duration
    return item.start + MIN_FRAME_SECONDS


def timeline_duration(items: Sequence[SubtitleItem], audio_duration: float = 0.0) -> float:
    """Use audio duration when available, otherwise derive a useful static range."""
    if math.isfinite(audio_duration) and audio_duration > 0:
        return audio_duration
    if not items:
        return 1.0
    return max(
        MIN_FRAME_SECONDS,
        *(item_display_end(items, index) for index in range(len(items))),
    )


def build_timeline_layout(
    items: Sequence[SubtitleItem],
    audio_duration: float = 0.0,
) -> TimelineLayout:
    """Assign the first available lane to each interval using a stable sweep."""
    ordered = sorted(
        (
            (index, item.start, item_display_end(items, index, audio_duration), item.color)
            for index, item in enumerate(items)
        ),
        key=lambda value: (value[1], value[0]),
    )
    lane_ends: list[float] = []
    blocks: list[TimelineBlock] = []
    for row, start, end, color in ordered:
        lane = next(
            (candidate for candidate, lane_end in enumerate(lane_ends) if lane_end <= start + _EPSILON),
            None,
        )
        if lane is None:
            lane = len(lane_ends)
            lane_ends.append(end)
        else:
            lane_ends[lane] = end
        blocks.append(TimelineBlock(row, start, end, color, lane))
    return TimelineLayout(tuple(blocks), max(1, len(lane_ends)))


def playback_intensity(
    item: SubtitleItem,
    position: float,
    display_end: float | None = None,
) -> float:
    """Return the subtitle's opacity in ``[0, 1]`` at a playback position.

    The start is inclusive and the end is exclusive.  Fade durations are
    clamped to the display interval so even a chart message without a stored
    end remains well-defined.
    """
    end = display_end if display_end is not None else item.end
    if end is None:
        end = item.start + max(MIN_FRAME_SECONDS, item.fade_in + item.fade_out)
    duration = end - item.start
    if (
        not math.isfinite(position)
        or not math.isfinite(duration)
        or duration <= 0
        or position < item.start
        or position >= end
    ):
        return 0.0

    elapsed = position - item.start
    fade_in = min(max(0.0, item.fade_in), duration)
    fade_out = min(max(0.0, item.fade_out), max(0.0, duration - fade_in))
    if fade_in > 0 and elapsed < fade_in:
        return min(1.0, max(0.0, elapsed / fade_in))
    remaining = end - position
    if fade_out > 0 and remaining < fade_out:
        return min(1.0, max(0.0, remaining / fade_out))
    return 1.0
