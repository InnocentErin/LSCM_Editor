"""LRC parser, including repeated timestamps and the standard offset tag."""
from __future__ import annotations

from pathlib import Path
import re

from .common import FormatError, read_text
from ..models.common import RichText
from ..models.lrc import LrcDocument, LyricLine

_TIMESTAMP = re.compile(r"\[(\d{1,3}):(\d{1,2}(?:\.\d{1,3})?)\]")
_METADATA = re.compile(r"^\[([A-Za-z]+):(.*)\]$")


def parse_lrc(path: str | Path) -> LrcDocument:
    document = LrcDocument(source_path=Path(path))
    pending: list[tuple[int, float, str]] = []
    for line_number, raw in enumerate(read_text(path).splitlines(), 1):
        line = raw.strip("\ufeff")
        if not line.strip():
            continue
        matches = list(_TIMESTAMP.finditer(line))
        if matches and all(match.start() == 0 for match in matches[:1]):
            prefix_end = 0
            starts: list[float] = []
            for match in matches:
                if match.start() != prefix_end:
                    break
                minutes = int(match.group(1))
                seconds = float(match.group(2))
                if seconds >= 60:
                    raise FormatError(f"LRC 第 {line_number} 行秒数必须小于 60")
                starts.append(minutes * 60 + seconds)
                prefix_end = match.end()
            content = line[prefix_end:]
            for start in starts:
                pending.append((line_number, start, content))
            continue
        metadata = _METADATA.fullmatch(line.strip())
        if metadata:
            key, value = metadata.group(1).lower(), metadata.group(2).strip()
            document.metadata[key] = value
            if key == "offset":
                try:
                    document.offset_ms = int(value)
                except ValueError as exc:
                    raise FormatError(f"LRC 第 {line_number} 行 offset 必须是整数毫秒") from exc
            continue
        document.warnings.append(f"第 {line_number} 行没有时间戳，已忽略")
    for line_number, start, content in pending:
        adjusted = start + document.offset_ms / 1000.0
        document.lines.append(LyricLine(adjusted, RichText.from_plain(content), line_number))
    document.lines.sort(key=lambda item: (item.start, item.source_index))
    return document


def lyric_items(document: LrcDocument):
    from ..models.common import SubtitleItem

    return [
        SubtitleItem(
            uid=f"lrc-{index}",
            rich_text=line.rich_text,
            start=line.start,
            extra={"source_index": line.source_index},
        )
        for index, line in enumerate(document.lines)
    ]
