"""SubRip (.srt) parser with strict chronological fields."""
from __future__ import annotations

from pathlib import Path
import re

from .common import FormatError, read_text
from .rich_text import parse_rich_text
from ..models.srt import SrtCue, SrtDocument

_TIME = re.compile(r"(\d+):([0-5]?\d):([0-5]?\d)[,.](\d{1,3})")
_TIMING = re.compile(r"^\s*(\d+:[0-5]?\d:[0-5]?\d[,.]\d{1,3})\s*-->\s*(\d+:[0-5]?\d:[0-5]?\d[,.]\d{1,3})(?:\s+(.*?))?\s*$")


def timestamp_to_seconds(value: str) -> float:
    match = _TIME.fullmatch(value.strip())
    if not match:
        raise FormatError(f"无效 SRT 时间：{value}")
    hours, minutes, seconds, milliseconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(milliseconds.ljust(3, "0")) / 1000


def parse_srt(path: str | Path) -> SrtDocument:
    document = SrtDocument(source_path=Path(path))
    text = read_text(path).replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return document
    blocks = re.split(r"\n[ \t]*\n", text)
    for block_number, block in enumerate(blocks, 1):
        lines = block.split("\n")
        if not lines:
            continue
        number = block_number
        timing_index = 0
        if lines[0].strip().isdigit():
            number = int(lines[0].strip())
            timing_index = 1
        if timing_index >= len(lines):
            raise FormatError(f"SRT 第 {block_number} 段缺少时间行")
        match = _TIMING.fullmatch(lines[timing_index])
        if not match:
            raise FormatError(f"SRT 第 {block_number} 段时间行格式错误")
        start, end = timestamp_to_seconds(match.group(1)), timestamp_to_seconds(match.group(2))
        if end <= start:
            raise FormatError(f"SRT 第 {block_number} 段结束时间必须晚于开始时间")
        content = "\n".join(lines[timing_index + 1:])
        try:
            rich = parse_rich_text(content)
        except FormatError as exc:
            raise FormatError(f"SRT 第 {block_number} 段：{exc}") from exc
        document.cues.append(SrtCue(number, start, end, rich, match.group(3) or ""))
    return document


def srt_items(document: SrtDocument):
    from ..models.common import SubtitleItem

    return [
        SubtitleItem(
            uid=f"srt-{cue.number}-{index}",
            rich_text=cue.rich_text,
            start=cue.start,
            end=cue.end,
            extra={"srt_number": cue.number, "srt_settings": cue.settings},
        )
        for index, cue in enumerate(document.cues)
    ]
