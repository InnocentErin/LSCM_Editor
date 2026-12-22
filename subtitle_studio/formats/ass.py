"""ASS parser and converter to format-neutral subtitle rows.

The parser reads ``[Script Info]``, ``[V4+ Styles]`` and ``[Events]`` sections,
maps each dialogue event through its named style, and exposes the same
``*_items`` interface used by LRC and SRT so the rest of the application can
treat ASS as just another subtitle source.

ASS colours use the ``&HAABBGGRR&`` ordering and are normalised to ``#RRGGBB``.
Inline override blocks (``{\\...}``) contribute per-character rich-text runs,
while the whole-line style drives the row-level colour/size/weight/alignment.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import re
from typing import Optional

from .common import FormatError, read_text
from ..models.ass import AssDocument, AssEvent, AssStyle
from ..models.common import RichText, StyledRun

_ASS_TIME = re.compile(r"^(\d+):(\d{1,2}):(\d{1,2})[.](\d{1,2})$")
_ASS_COLOR = re.compile(r"^&H([0-9a-fA-F]{2})?([0-9a-fA-F]{6})&?$")
_ASS_ALIGNMENT = {
    1: "lowerLeft", 2: "lowerCenter", 3: "lowerRight",
    4: "middleLeft", 5: "middleCenter", 6: "middleRight",
    7: "upperLeft", 8: "upperCenter", 9: "upperRight",
}

# ``\\name`` followed by ``(args)``, an ``&H...&`` colour, a number, or raw text.
_TAG = re.compile(r"\\(?P<name>[1-4]?[A-Za-z]+)(?P<arg>\([^()]*\)|&H[0-9a-fA-F]*&?|-?\d+(?:\.\d+)?|[^\\]*)")
_OVERRIDE_BLOCK = re.compile(r"\{([^{}]*)\}")

_STYLE_FIELDS = {
    "name": "name", "fontname": "fontname", "fontsize": "fontsize",
    "primarycolour": "primary_color", "secondarycolour": "secondary_color",
    "outlinecolour": "outline_color", "backcolour": "back_color",
    "bold": "bold", "italic": "italic", "underline": "underline", "strikeout": "strike_out",
    "scalex": "scale_x", "scaley": "scale_y", "spacing": "spacing", "angle": "angle",
    "borderstyle": "border_style", "outline": "outline", "shadow": "shadow",
    "alignment": "alignment", "marginl": "margin_l", "marginr": "margin_r",
    "marginv": "margin_v", "encoding": "encoding",
}
_EVENT_FIELDS = {
    "layer": "layer", "start": "start", "end": "end", "style": "style_name",
    "name": "name", "marginl": "margin_l", "marginr": "margin_r",
    "marginv": "margin_v", "effect": "effect", "text": "text",
}
_INT_FIELDS = {"fontsize", "border_style", "alignment", "margin_l", "margin_r", "margin_v", "encoding"}
_FLOAT_FIELDS = {"scale_x", "scale_y", "spacing", "angle", "outline", "shadow"}
_BOOL_FIELDS = {"bold", "italic", "underline", "strike_out"}
_COLOR_FIELDS = {"primary_color", "secondary_color", "outline_color", "back_color"}


def parse_ass_time(value: str) -> float:
    match = _ASS_TIME.fullmatch(value.strip())
    if not match:
        raise FormatError(f"无效 ASS 时间：{value!r}，应为 H:MM:SS.CC")
    hours, minutes, seconds, centiseconds = match.groups()
    return (
        int(hours) * 3600 + int(minutes) * 60 + int(seconds)
        + int(centiseconds.ljust(2, "0")) / 100
    )


def parse_ass_color(value: str, default: str = "#FFFFFF") -> str:
    value = value.strip()
    if not value:
        return default
    match = _ASS_COLOR.fullmatch(value)
    if not match:
        raise FormatError(f"无效 ASS 颜色：{value!r}，应为 &HAABBGGRR& 或 &HBBGGRR&")
    bgr = match.group(2)
    return f"#{bgr[4:6]}{bgr[2:4]}{bgr[0:2]}".upper()


def ass_alignment(value: int) -> str:
    return _ASS_ALIGNMENT.get(value, "middleCenter")


def _int(value: str, default: int = 0) -> int:
    try:
        return int(value.strip())
    except ValueError:
        return default


def _float(value: str, default: float = 0.0) -> float:
    try:
        return float(value.strip())
    except ValueError:
        return default


def _bool(value: str) -> bool:
    return value.strip().lower() in {"-1", "1", "true", "yes"}


def _columns(header: str) -> list[str]:
    return [item.strip().lower() for item in header.split(":", 1)[-1].split(",")]


def _split_values(body: str, width: int) -> list[str]:
    return [part.strip() for part in body.split(",", max(width - 1, 0))]


def _style_from_values(values: list[str], columns: list[str]) -> AssStyle:
    row = dict(zip(columns, values))
    args: dict[str, object] = {}
    extra: dict[str, str] = {}
    for column, value in row.items():
        if not column:
            continue
        field = _STYLE_FIELDS.get(column)
        if field is None:
            extra[column] = value
            continue
        if field in _INT_FIELDS:
            args[field] = _int(value)
        elif field in _FLOAT_FIELDS:
            args[field] = _float(value, 100.0 if field in {"scale_x", "scale_y"} else 0.0)
        elif field in _BOOL_FIELDS:
            args[field] = _bool(value)
        elif field in _COLOR_FIELDS:
            default = "#FFFFFF" if field == "primary_color" else "#000000"
            try:
                args[field] = parse_ass_color(value, default)
            except FormatError:
                args[field] = default
        else:
            args[field] = value
    args.setdefault("name", "Default")
    args["extra"] = extra
    return AssStyle(**args)


def _event_from_values(values: list[str], columns: list[str], is_comment: bool) -> AssEvent:
    row = dict(zip(columns, values))
    args: dict[str, object] = {}
    extra: dict[str, str] = {}
    for column, value in row.items():
        if not column:
            continue
        field = _EVENT_FIELDS.get(column)
        if field is None:
            extra[column] = value
            continue
        if field in {"layer", "margin_l", "margin_r", "margin_v"}:
            args[field] = _int(value)
        elif field in {"start", "end"}:
            args[field] = parse_ass_time(value)
        else:
            args[field] = value
    args.setdefault("layer", 0)
    args.setdefault("start", 0.0)
    args.setdefault("end", 0.0)
    args.setdefault("style_name", "")
    args["is_comment"] = is_comment
    args["extra"] = extra
    return AssEvent(**args)


def _plain_text(segment: str) -> str:
    return segment.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")


def _base_run(style: AssStyle) -> StyledRun:
    return StyledRun("", bold=style.bold, italic=style.italic)


def _apply_tags(body: str, current: StyledRun, style: AssStyle, styles: dict[str, AssStyle]) -> StyledRun:
    for match in _TAG.finditer(body):
        name = match.group("name").lower()
        arg = (match.group("arg") or "").strip()
        if name in {"c", "1c"}:
            try:
                current = replace(current, color=parse_ass_color(arg))
            except FormatError:
                pass
        elif name == "fs":
            if arg.isdigit() and int(arg) > 0:
                current = replace(current, inline_size=int(arg))
        elif name == "b":
            current = replace(current, bold=arg not in {"0", "00", "000"})
        elif name == "i":
            current = replace(current, italic=arg not in {"0", "00"})
        elif name == "r":
            target = styles.get(arg, style) if arg else style
            current = _base_run(target)
    return current


def parse_ass_text(raw: str, style: AssStyle, styles: Optional[dict[str, AssStyle]] = None) -> RichText:
    """Decode an event's text into styled runs, honouring inline override blocks."""
    styles = styles or {}
    runs: list[StyledRun] = []
    current = _base_run(style)
    cursor = 0
    for block in _OVERRIDE_BLOCK.finditer(raw):
        segment = _plain_text(raw[cursor:block.start()])
        if segment:
            runs.append(replace(current, text=segment))
        cursor = block.end()
        current = _apply_tags(block.group(1), current, style, styles)
    tail = _plain_text(raw[cursor:])
    if tail:
        runs.append(replace(current, text=tail))
    return RichText(tuple(runs)).normalized()


def parse_ass(path: str | Path) -> AssDocument:
    document = AssDocument(source_path=Path(path))
    section = ""
    style_columns: list[str] = []
    event_columns: list[str] = []
    for line_number, raw in enumerate(read_text(path).replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        header = re.fullmatch(r"\[([^\]]+)\]", line)
        if header:
            section = header.group(1).strip().lower()
            continue
        if section not in {"script info", "v4 styles", "v4+ styles", "styles", "events"}:
            continue
        key, separator, body = line.partition(":")
        if not separator:
            continue
        key = key.strip().lower()
        if section == "script info":
            document.info[key] = body.strip()
        elif section in {"v4 styles", "v4+ styles", "styles"}:
            if key == "format":
                style_columns = _columns(line)
            elif key == "style":
                style = _style_from_values(_split_values(body, len(style_columns) or 1), style_columns)
                document.styles[style.name] = style
        elif section == "events":
            if key == "format":
                event_columns = _columns(line)
            elif key in {"dialogue", "comment"}:
                if not event_columns:
                    document.warnings.append(f"第 {line_number} 行出现在 Format 之前，已忽略")
                    continue
                document.events.append(_event_from_values(_split_values(body, len(event_columns)), event_columns, key == "comment"))
    return document


def ass_items(document: AssDocument):
    from ..models.common import SubtitleItem

    items = []
    for index, event in enumerate(document.events):
        if event.is_comment:
            continue
        style = document.styles.get(event.style_name) or AssStyle(name=event.style_name or "Default")
        rich_text = parse_ass_text(event.text, style, document.styles)
        items.append(SubtitleItem(
            uid=f"ass-{index}",
            rich_text=rich_text,
            color=style.primary_color,
            size=style.fontsize,
            start=event.start,
            end=event.end,
            align=ass_alignment(style.alignment),
            font_weight="bold" if style.bold else "regular",
            extra={
                "ass_index": index,
                "ass_style": style.name,
                "ass_layer": event.layer,
                "ass_name": event.name,
                "ass_effect": event.effect,
                "ass_margins": (event.margin_l, event.margin_r, event.margin_v),
            },
        ))
    return items
