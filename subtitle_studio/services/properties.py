"""Attribute clipboard: copy/paste a chosen subset of an element's properties.

Value copy/paste (Ctrl+C / Ctrl+V) moves plain cell text through the OS
clipboard.  Attribute copy/paste (Ctrl+Shift+C / Ctrl+Shift+V) moves a
structured bundle of fields.  Both share the OS clipboard, so the attribute
payload is prefixed with :data:`PROPERTY_MARKER`; a paste handler that reads
the clipboard can recognise an attribute payload by checking for that marker
instead of blindly inserting marked text into a cell.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any, Optional

from ..formats.rich_text import parse_rich_text, serialize_rich_text
from ..models.common import SubtitleItem

PROPERTY_MARKER = "SUBTITLE-STUDIO:PROPERTIES:v1:"

# Field order drives dialog display order and bundle serialization order.
COPYABLE_FIELDS = [
    "content", "position", "size", "letter_spacing", "layer", "order",
    "start", "fade_in", "fade_out", "end",
]
FIELD_LABELS = {
    "content": "内容",
    "position": "位置",
    "size": "大小",
    "letter_spacing": "字距",
    "layer": "图层",
    "order": "顺序",
    "start": "起始时间",
    "fade_in": "淡入时间",
    "fade_out": "淡出时间",
    "end": "结束时间",
}


@dataclass
class PropertyBundle:
    """A subset of copyable element properties, ready to paste onto another."""

    fields: dict[str, Any] = field(default_factory=dict)

    @property
    def names(self) -> list[str]:
        return [name for name in COPYABLE_FIELDS if name in self.fields]


def collect_bundle(item: SubtitleItem, fields: list[str]) -> PropertyBundle:
    data: dict[str, Any] = {}
    for name in fields:
        if name == "content":
            data[name] = copy.deepcopy(item.rich_text)
        elif name == "position":
            data[name] = [item.x, item.y]
        else:
            data[name] = copy.deepcopy(getattr(item, name))
    return PropertyBundle(data)


def apply_bundle(item: SubtitleItem, bundle: PropertyBundle) -> None:
    data = bundle.fields
    if "content" in data:
        item.rich_text = copy.deepcopy(data["content"])
    if "position" in data:
        item.x, item.y = data["position"][0], data["position"][1]
    for name in COPYABLE_FIELDS:
        if name in data and name not in {"content", "position"}:
            setattr(item, name, copy.deepcopy(data[name]))


def encode_bundle(bundle: PropertyBundle) -> str:
    payload = {name: _serialize(name, value) for name, value in bundle.fields.items()}
    return PROPERTY_MARKER + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def decode_bundle(text: Optional[str]) -> Optional[PropertyBundle]:
    """Decode a marked attribute payload; ``None`` for plain text / other data."""
    if not isinstance(text, str) or not text.startswith(PROPERTY_MARKER):
        return None
    try:
        payload = json.loads(text[len(PROPERTY_MARKER):])
    except (json.JSONDecodeError, ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    fields: dict[str, Any] = {}
    for name in COPYABLE_FIELDS:
        if name in payload:
            try:
                fields[name] = _deserialize(name, payload[name])
            except (ValueError, TypeError):
                continue
    return PropertyBundle(fields) if fields else None


def _serialize(name: str, value: Any) -> Any:
    if name == "content":
        return serialize_rich_text(value)
    return value


def _deserialize(name: str, raw: Any):
    if name == "content":
        return parse_rich_text(raw)
    return copy.deepcopy(raw)
