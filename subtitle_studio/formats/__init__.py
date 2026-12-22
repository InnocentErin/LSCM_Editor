"""Format parsers and serializers."""
from __future__ import annotations

from pathlib import Path

from .common import FormatError, load_json


def load_document(path: str | Path):
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".lrc":
        from .lrc import parse_lrc
        return parse_lrc(path)
    if suffix == ".srt":
        from .srt import parse_srt
        return parse_srt(path)
    if suffix == ".ass":
        from .ass import parse_ass
        return parse_ass(path)
    if suffix == ".json":
        raw = load_json(path)
        if "event_order_list" in raw or "time_base" in raw:
            from .chart import parse_chart
            return parse_chart(path)
        if any(key in raw for key in ("texts", "sprites", "controllers", "templates", "note_controllers")):
            from .storyboard import parse_storyboard
            return parse_storyboard(path)
        raise FormatError("无法判断 JSON 类型：缺少谱面或故事板特征字段")
    raise FormatError("仅支持 .lrc、.srt、.ass、谱面 .json 和故事板 .json")
