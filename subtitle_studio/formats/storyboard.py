"""Storyboard JSON parsing and subtitle text-object generation."""
from __future__ import annotations

import copy
from dataclasses import fields
from pathlib import Path
from typing import Any

from .common import FormatError, load_json
from .rich_text import parse_rich_text, serialize_rich_text
from ..models.common import SubtitleItem
from ..models.storyboard import StoryboardDocument, StoryboardState, StoryboardText

_STATE_NAMES = {field.name for field in fields(StoryboardState)}
_TEXT_META = {"id", "target_id", "parent_id", "states", "note"}
_ROOT_KEYS = {
    "texts", "templates", "sprites", "lines", "videos", "controllers",
    "note_controllers", "triggers",
}
INSTANT_EPSILON = 0.0001


def state_from_dict(raw: dict[str, Any]) -> StoryboardState:
    values = {name: copy.deepcopy(raw[name]) for name in _STATE_NAMES if name in raw}
    values["extra"] = {key: copy.deepcopy(value) for key, value in raw.items() if key not in _STATE_NAMES}
    return StoryboardState(**values)


def state_to_dict(state: StoryboardState) -> dict[str, Any]:
    raw = copy.deepcopy(state.extra)
    for name in _STATE_NAMES:
        if name == "extra":
            continue
        value = getattr(state, name)
        if value is not None:
            raw[name] = copy.deepcopy(value)
    return raw


def text_from_dict(raw: dict[str, Any]) -> StoryboardText:
    initial_raw = {key: copy.deepcopy(value) for key, value in raw.items() if key not in _TEXT_META}
    return StoryboardText(
        initial=state_from_dict(initial_raw), id=raw.get("id"), target_id=raw.get("target_id"),
        parent_id=raw.get("parent_id"),
        states=[state_from_dict(state) for state in raw.get("states", [])],
        note=copy.deepcopy(raw.get("note")),
    )


def text_to_dict(text: StoryboardText) -> dict[str, Any]:
    raw = state_to_dict(text.initial)
    if text.id is not None:
        raw["id"] = text.id
    if text.target_id is not None:
        raw["target_id"] = text.target_id
    if text.parent_id is not None:
        raw["parent_id"] = text.parent_id
    if text.note is not None:
        raw["note"] = copy.deepcopy(text.note)
    raw["states"] = [state_to_dict(state) for state in text.states]
    return raw


def parse_storyboard(path: str | Path) -> StoryboardDocument:
    raw = load_json(path)
    try:
        return StoryboardDocument(
            texts=[text_from_dict(item) for item in raw.get("texts", [])],
            templates=copy.deepcopy(raw.get("templates", {})),
            sprites=copy.deepcopy(raw.get("sprites", [])),
            lines=copy.deepcopy(raw.get("lines", [])),
            videos=copy.deepcopy(raw.get("videos", [])),
            controllers=copy.deepcopy(raw.get("controllers", [])),
            note_controllers=copy.deepcopy(raw.get("note_controllers", [])),
            triggers=copy.deepcopy(raw.get("triggers", [])),
            extra={key: copy.deepcopy(value) for key, value in raw.items() if key not in _ROOT_KEYS},
            source_path=Path(path),
        )
    except (TypeError, AttributeError) as exc:
        raise FormatError(f"故事板 texts/states 结构错误：{exc}") from exc


def storyboard_to_dict(document: StoryboardDocument) -> dict[str, Any]:
    raw = copy.deepcopy(document.extra)
    raw.update({
        "templates": copy.deepcopy(document.templates),
        "texts": [text_to_dict(text) for text in document.texts],
        "sprites": copy.deepcopy(document.sprites), "lines": copy.deepcopy(document.lines),
        "videos": copy.deepcopy(document.videos), "controllers": copy.deepcopy(document.controllers),
        "note_controllers": copy.deepcopy(document.note_controllers),
        "triggers": copy.deepcopy(document.triggers),
    })
    return raw


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _is_editable_text(text: StoryboardText) -> bool:
    return (
        text.target_id is None
        and isinstance(text.initial.text, str)
        and _number(text.initial.time) is not None
        and all(
            _number(state.time) is not None or state.time is None
            for state in text.states
        )
    )


def _state_times(text: StoryboardText) -> list[tuple[StoryboardState, float]]:
    start = float(text.initial.time)
    previous = start
    result: list[tuple[StoryboardState, float]] = []
    for state in text.states:
        if _number(state.add_time) is not None:
            actual = previous + float(state.add_time)
        elif _number(state.relative_time) is not None:
            actual = start + float(state.relative_time)
        elif _number(state.time) is not None:
            actual = float(state.time)
        else:
            actual = previous
        result.append((state, actual))
        previous = actual
    return result


def storyboard_items(document: StoryboardDocument) -> list[SubtitleItem]:
    items: list[SubtitleItem] = []
    for index, text in enumerate(document.texts):
        if not _is_editable_text(text):
            document.warnings.append(
                f"文本对象 {text.id or index} 使用相对音符时间/目标控制或无正文，已原样保留但未列入表格"
            )
            continue
        initial = text.initial
        start = float(initial.time)
        timed_states = _state_times(text)
        opacity_states = [(state.opacity, actual) for state, actual in timed_states if state.opacity is not None]
        end_candidates = [actual for state, actual in timed_states if state.opacity is not None or state.destroy]
        end = max(end_candidates, default=start + 2.0)
        initial_opacity = float(initial.opacity if initial.opacity is not None else 0)
        fade_in = 0.0
        if initial_opacity <= 0:
            for opacity, actual in opacity_states:
                if opacity > 0:
                    fade_in = max(0.0, actual - start)
                    break
        fade_out = 0.0
        if len(opacity_states) >= 2 and opacity_states[-1][0] == 0:
            previous_opacity, previous_time = opacity_states[-2]
            if previous_opacity > 0:
                fade_out = max(0.0, opacity_states[-1][1] - previous_time)
        rich = parse_rich_text(initial.text or "")
        uid = initial.extra.get("id") or text.id or f"storyboard-{index}"
        items.append(SubtitleItem(
            uid=str(uid), rich_text=rich, color=initial.color or "#FFFFFF",
            x=initial.x if initial.x is not None else 0,
            y=initial.y if initial.y is not None else -180,
            size=initial.size or 20, start=start, end=end,
            fade_in=fade_in, fade_out=fade_out,
            align=initial.align or "middleCenter", font_weight=initial.font_weight or "regular",
            letter_spacing=initial.letter_spacing or 0.0, layer=initial.layer if initial.layer is not None else 2,
            order=initial.order if initial.order is not None else 100,
            extra={
                "storyboard_raw": text_to_dict(text), "source_id": text.id,
                "storyboard_timing": (start, fade_in, fade_out, end),
            },
        ))
    return items


def _opacity_states(item: SubtitleItem) -> list[dict[str, Any]]:
    assert item.end is not None
    states: list[dict[str, Any]] = []
    if item.fade_in > 0:
        states.append({"time": item.start + item.fade_in, "opacity": 1, "easing": "linear"})
    else:
        states.append({"time": item.start, "opacity": 1, "easing": "linear"})
    hold_until = item.end - item.fade_out
    states.append({"time": hold_until, "opacity": 1, "easing": "linear"})
    if item.fade_out > 0:
        states.append({"time": item.end, "opacity": 0, "destroy": True, "easing": "linear"})
    else:
        states.append({"time": item.end + INSTANT_EPSILON, "opacity": 0, "destroy": True, "easing": "linear"})
    return states


def _generated_text(item: SubtitleItem, index: int, used_ids: set[str]) -> dict[str, Any]:
    raw = copy.deepcopy(item.extra.get("storyboard_raw", {}))
    identifier = str(item.extra.get("source_id") or f"subtitle_{index:04d}")
    while identifier in used_ids:
        identifier += "_sub"
    used_ids.add(identifier)
    preserved_states = []
    for state in raw.get("states", []):
        if not isinstance(state, dict):
            continue
        cleaned = {key: copy.deepcopy(value) for key, value in state.items() if key not in {"opacity", "destroy"}}
        meaningful = set(cleaned) - {"time", "relative_time", "add_time", "easing", "commit"}
        if meaningful:
            preserved_states.append(cleaned)
    original_timing = item.extra.get("storyboard_timing")
    current_timing = (item.start, item.fade_in, item.fade_out, item.end)
    timing_unchanged = (
        original_timing is not None
        and all(abs(float(old) - float(new)) <= 1e-6 for old, new in zip(original_timing, current_timing))
    )
    states = copy.deepcopy(raw.get("states", [])) if timing_unchanged else preserved_states + _opacity_states(item)
    raw.update({
        "id": identifier, "time": item.start, "text": serialize_rich_text(item.rich_text),
        "color": item.color, "size": item.size,
        "opacity": 0 if item.fade_in > 0 else 1,
        "x": item.x, "y": item.y, "layer": item.layer, "order": item.order,
        "align": item.align, "font_weight": item.font_weight,
        "letter_spacing": item.letter_spacing,
        "states": states,
    })
    raw.pop("target_id", None)
    return raw


def items_to_storyboard(items: list[SubtitleItem], template: StoryboardDocument | None = None) -> StoryboardDocument:
    document = copy.deepcopy(template) if template else StoryboardDocument()
    preserved = [copy.deepcopy(text) for text in document.texts if not _is_editable_text(text)]
    used_ids = {text.id for text in preserved if text.id}
    generated = [text_from_dict(_generated_text(item, index, used_ids)) for index, item in enumerate(items)]
    document.texts = generated + preserved
    return document


def new_storyboard() -> StoryboardDocument:
    return StoryboardDocument()
