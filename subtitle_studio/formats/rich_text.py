"""Safe parser/serializer for the Unity-style rich text used by both targets."""
from __future__ import annotations

from dataclasses import replace
import re

from .common import FormatError
from ..models.common import RichText, StyledRun, normalize_color

_TAG = re.compile(r"<[^>]*>")
_COLOR = re.compile(r"^color=(#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6})$")
_FONT_COLOR = re.compile(r"^font\s+color=[\"']?(#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6})[\"']?$", re.I)
_SIZE = re.compile(r"^size=(\d+)$")


def parse_rich_text(source: str) -> RichText:
    runs: list[StyledRun] = []
    style = StyledRun("")
    stack: list[tuple[str, StyledRun]] = []
    cursor = 0

    def append(text: str) -> None:
        if text:
            runs.append(replace(style, text=text))

    for match in _TAG.finditer(source):
        append(source[cursor:match.start()])
        cursor = match.end()
        token = match.group(0)
        body = token[1:-1].strip()
        lower = body.lower()
        if lower.startswith("/"):
            name = lower[1:].strip()
            if name == "font":
                name = "color"
            if name not in {"color", "b", "i", "size"}:
                raise FormatError(f"不支持的富文本闭合标签：{token}")
            if not stack or stack[-1][0] != name:
                raise FormatError(f"富文本标签嵌套错误：{token}")
            _, style = stack.pop()
            continue
        color_match = _COLOR.fullmatch(body) or _FONT_COLOR.fullmatch(body)
        if color_match:
            stack.append(("color", style))
            style = replace(style, color=normalize_color(color_match.group(1)))
        elif lower in {"b", "i"}:
            stack.append((lower, style))
            style = replace(style, bold=True) if lower == "b" else replace(style, italic=True)
        elif (size_match := _SIZE.fullmatch(body)):
            stack.append(("size", style))
            style = replace(style, inline_size=int(size_match.group(1)))
        else:
            raise FormatError(f"不支持或不完整的富文本标签：{token}")
    append(source[cursor:])
    if stack:
        raise FormatError(f"富文本标签未闭合：{stack[-1][0]}")
    return RichText(tuple(runs)).normalized()


def serialize_rich_text(value: RichText) -> str:
    parts: list[str] = []
    for run in value.normalized().runs:
        text = run.text
        if run.inline_size is not None:
            text = f"<size={run.inline_size}>{text}</size>"
        if run.italic:
            text = f"<i>{text}</i>"
        if run.bold:
            text = f"<b>{text}</b>"
        if run.color:
            text = f"<color={normalize_color(run.color)}>{text}</color>"
        parts.append(text)
    return "".join(parts)
