"""Shared value objects used by every subtitle/document format."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import re
from typing import Any, Iterator, Optional, Union

Coordinate = Union[int, float, str]
_HEX_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


def normalize_color(value: str) -> str:
    value = value.strip()
    if not _HEX_COLOR.fullmatch(value):
        raise ValueError(f"无效颜色：{value!r}，请使用 #RGB 或 #RRGGBB")
    if len(value) == 4:
        value = "#" + "".join(ch * 2 for ch in value[1:])
    return value.upper()


@dataclass(frozen=True)
class StyledRun:
    """A run of text sharing the same rich-text style."""

    text: str
    color: Optional[str] = None
    bold: bool = False
    italic: bool = False
    inline_size: Optional[int] = None

    def __post_init__(self) -> None:
        if self.color:
            object.__setattr__(self, "color", normalize_color(self.color))
        if self.inline_size is not None and self.inline_size <= 0:
            raise ValueError("行内字号必须为正整数")


@dataclass(frozen=True)
class RichText:
    """Immutable styled text; editing returns a new value."""

    runs: tuple[StyledRun, ...] = ()

    @classmethod
    def from_plain(cls, text: str, color: Optional[str] = None) -> "RichText":
        return cls((StyledRun(text, color),)) if text else cls()

    @property
    def plain_text(self) -> str:
        return "".join(run.text for run in self.runs)

    def __len__(self) -> int:
        return len(self.plain_text)

    def iter_characters(self) -> Iterator[tuple[str, StyledRun]]:
        for run in self.runs:
            for char in run.text:
                yield char, run

    def normalized(self) -> "RichText":
        merged: list[StyledRun] = []
        for run in self.runs:
            if not run.text:
                continue
            if merged:
                previous = merged[-1]
                if replace(previous, text="") == replace(run, text=""):
                    merged[-1] = replace(previous, text=previous.text + run.text)
                    continue
            merged.append(run)
        return RichText(tuple(merged))

    def with_color(self, start: int, end: int, color: str) -> "RichText":
        """Set colors on the half-open character range [start, end)."""
        color = normalize_color(color)
        if start < 0 or end < start or end > len(self):
            raise ValueError("字符颜色范围越界")
        if start == end:
            return self
        result: list[StyledRun] = []
        cursor = 0
        for run in self.runs:
            run_end = cursor + len(run.text)
            if run_end <= start or cursor >= end:
                result.append(run)
            else:
                local_start = max(0, start - cursor)
                local_end = min(len(run.text), end - cursor)
                if local_start:
                    result.append(replace(run, text=run.text[:local_start]))
                result.append(replace(run, text=run.text[local_start:local_end], color=color))
                if local_end < len(run.text):
                    result.append(replace(run, text=run.text[local_end:]))
            cursor = run_end
        return RichText(tuple(result)).normalized()

    def with_colors_at(self, indices, color: str) -> "RichText":
        """Set colors on arbitrary single-character positions, in one pass.

        Unlike :meth:`with_color`, which colors a contiguous range, this takes
        any iterable of character indices (typically the selected "字块" in the
        color panel) and recolors exactly those characters while preserving the
        other style attributes of each affected run. Out-of-range indices are
        silently ignored, and an empty selection returns ``self`` unchanged.
        """
        color = normalize_color(color)
        selected = {index for index in indices if 0 <= index < len(self)}
        if not selected:
            return self
        result: list[StyledRun] = []
        cursor = 0
        for run in self.runs:
            text = run.text
            if not text:
                continue
            start = 0
            while start < len(text):
                target = (cursor + start) in selected
                end = start + 1
                while end < len(text) and ((cursor + end) in selected) == target:
                    end += 1
                chunk = text[start:end]
                result.append(replace(run, text=chunk, color=color) if target else replace(run, text=chunk))
                start = end
            cursor += len(text)
        return RichText(tuple(result)).normalized()

    def with_text(self, text: str) -> "RichText":
        """Replace content while retaining the first run's style."""
        style = self.runs[0] if self.runs else StyledRun("")
        return RichText((replace(style, text=text),)).normalized()


@dataclass
class SubtitleItem:
    """Format-neutral editable row shown by the desktop table.

    Seconds are always used in the UI. Chart ticks are derived only at export.
    Unknown source data belongs in ``extra`` and is never interpreted as text.
    """

    uid: str
    rich_text: RichText
    color: str = "#FFFFFF"
    x: Coordinate = 0
    y: Coordinate = -180
    size: int = 40
    start: float = 0.0
    fade_in: float = 0.0
    fade_out: float = 0.0
    end: Optional[float] = None
    align: str = "middleCenter"
    font_weight: str = "regular"
    letter_spacing: float = 0.0
    layer: int = 2
    order: int = 100
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def text(self) -> str:
        return self.rich_text.plain_text

    def __post_init__(self) -> None:
        self.color = normalize_color(self.color)
