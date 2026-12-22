"""Cytus II chart domain model with lossless extension-field storage."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .common import RichText


@dataclass
class ChartPage:
    start_tick: int
    end_tick: int
    scan_line_direction: int
    position_function: dict[str, Any] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class Tempo:
    tick: int
    value: int


@dataclass
class ChartEvent:
    type: int
    args: str
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def is_message(self) -> bool:
        return self.type == 8


@dataclass
class ChartEventOrder:
    tick: int
    events: list[ChartEvent] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class ChartNote:
    """All standardized note fields plus unrecognized fields."""

    page_index: int = 0
    type: int = 0
    id: int = 0
    tick: int = 0
    x: float = 0.0
    has_sibling: bool = False
    hold_tick: int = 0
    next_id: int = -1
    is_forward: bool = False
    note_direction: int = 0
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class MessageEvent:
    tick: int
    rich_text: RichText
    color: str


@dataclass
class ChartDocument:
    format_version: int = 1
    time_base: int = 480
    start_offset_time: float = 0.0
    end_offset_time: float = 0.0
    is_start_without_ui: bool = False
    pages: list[ChartPage] = field(default_factory=list)
    tempos: list[Tempo] = field(default_factory=list)
    event_orders: list[ChartEventOrder] = field(default_factory=list)
    notes: list[ChartNote] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)
    source_path: Optional[Path] = None
    warnings: list[str] = field(default_factory=list)
