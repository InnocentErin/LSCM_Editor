"""Chart JSON <-> typed model and editable subtitle rows."""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from .common import FormatError, load_json
from .rich_text import parse_rich_text, serialize_rich_text
from ..models.chart import ChartDocument, ChartEvent, ChartEventOrder, ChartNote, ChartPage, Tempo
from ..models.common import SubtitleItem
from ..services.timebase import TempoMap

_PAGE_KEYS = {"start_tick", "end_tick", "scan_line_direction", "PositionFunction"}
_NOTE_KEYS = {
    "page_index", "type", "id", "tick", "x", "has_sibling", "hold_tick",
    "next_id", "is_forward", "NoteDirection",
}
_ROOT_KEYS = {
    "format_version", "time_base", "start_offset_time", "end_offset_time",
    "is_start_without_ui", "page_list", "tempo_list", "event_order_list", "note_list",
}


def parse_chart(path: str | Path) -> ChartDocument:
    raw = load_json(path)
    try:
        pages = [
            ChartPage(
                page["start_tick"], page["end_tick"], page["scan_line_direction"],
                copy.deepcopy(page.get("PositionFunction", {})),
                {k: copy.deepcopy(v) for k, v in page.items() if k not in _PAGE_KEYS},
            )
            for page in raw.get("page_list", [])
        ]
        tempos = [Tempo(int(item["tick"]), int(item["value"])) for item in raw.get("tempo_list", [])]
        orders = [
            ChartEventOrder(
                int(order["tick"]),
                [ChartEvent(int(event["type"]), str(event.get("args", "")), {k: copy.deepcopy(v) for k, v in event.items() if k not in {"type", "args"}}) for event in order.get("event_list", [])],
                {k: copy.deepcopy(v) for k, v in order.items() if k not in {"tick", "event_list"}},
            )
            for order in raw.get("event_order_list", [])
        ]
        notes = []
        for note in raw.get("note_list", []):
            notes.append(ChartNote(
                page_index=note.get("page_index", 0), type=note.get("type", 0), id=note.get("id", 0),
                tick=note.get("tick", 0), x=note.get("x", 0.0), has_sibling=note.get("has_sibling", False),
                hold_tick=note.get("hold_tick", 0), next_id=note.get("next_id", -1),
                is_forward=note.get("is_forward", False), note_direction=note.get("NoteDirection", 0),
                extra={k: copy.deepcopy(v) for k, v in note.items() if k not in _NOTE_KEYS},
            ))
        document = ChartDocument(
            format_version=raw.get("format_version", 1), time_base=raw.get("time_base", 480),
            start_offset_time=raw.get("start_offset_time", 0.0), end_offset_time=raw.get("end_offset_time", 0.0),
            is_start_without_ui=raw.get("is_start_without_ui", False), pages=pages, tempos=tempos,
            event_orders=orders, notes=notes,
            extra={k: copy.deepcopy(v) for k, v in raw.items() if k not in _ROOT_KEYS}, source_path=Path(path),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise FormatError(f"谱面字段缺失或类型错误：{exc}") from exc
    TempoMap(document.time_base, document.tempos)  # Validate on import.
    return document


def chart_to_dict(document: ChartDocument) -> dict[str, Any]:
    raw = copy.deepcopy(document.extra)
    raw.update({
        "format_version": document.format_version, "time_base": document.time_base,
        "start_offset_time": document.start_offset_time, "end_offset_time": document.end_offset_time,
        "is_start_without_ui": document.is_start_without_ui,
        "page_list": [
            {**copy.deepcopy(page.extra), "start_tick": page.start_tick, "end_tick": page.end_tick,
             "scan_line_direction": page.scan_line_direction, **({"PositionFunction": copy.deepcopy(page.position_function)} if page.position_function else {})}
            for page in document.pages
        ],
        "tempo_list": [{"tick": tempo.tick, "value": tempo.value} for tempo in document.tempos],
        "event_order_list": [
            {**copy.deepcopy(order.extra), "tick": order.tick,
             "event_list": [{**copy.deepcopy(event.extra), "type": event.type, "args": event.args} for event in order.events]}
            for order in document.event_orders if order.events
        ],
        "note_list": [
            {**copy.deepcopy(note.extra), "page_index": note.page_index, "type": note.type, "id": note.id,
             "tick": note.tick, "x": note.x, "has_sibling": note.has_sibling, "hold_tick": note.hold_tick,
             "next_id": note.next_id, "is_forward": note.is_forward, "NoteDirection": note.note_direction}
            for note in document.notes
        ],
    })
    return raw


def chart_items(document: ChartDocument) -> list[SubtitleItem]:
    tempo_map = TempoMap(document.time_base, document.tempos)
    items: list[SubtitleItem] = []
    for order in sorted(document.event_orders, key=lambda value: value.tick):
        for event in order.events:
            if not event.is_message:
                continue
            if "," not in event.args:
                raise FormatError(f"Tick {order.tick} 的文字事件缺少“,颜色”后缀")
            content, color = event.args.rsplit(",", 1)
            items.append(SubtitleItem(
                uid=f"chart-{order.tick}-{len(items)}", rich_text=parse_rich_text(content), color=color,
                start=tempo_map.to_seconds(order.tick), size=20,
                extra={"source_tick": order.tick},
            ))
    return items


def items_to_chart(items: list[SubtitleItem], template: ChartDocument | None = None) -> ChartDocument:
    document = copy.deepcopy(template) if template else ChartDocument(tempos=[Tempo(0, 500000)])
    tempo_map = TempoMap(document.time_base, document.tempos)
    for order in document.event_orders:
        order.events = [event for event in order.events if not event.is_message]
    by_tick = {order.tick: order for order in document.event_orders}
    for item in items:
        tick = tempo_map.to_tick(item.start)
        order = by_tick.get(tick)
        if order is None:
            order = ChartEventOrder(tick)
            by_tick[tick] = order
            document.event_orders.append(order)
        args = f"{serialize_rich_text(item.rich_text)},{item.color}"
        order.events.append(ChartEvent(8, args))
    document.event_orders.sort(key=lambda order: order.tick)
    return document


def new_chart() -> ChartDocument:
    return ChartDocument(tempos=[Tempo(0, 500000)])
