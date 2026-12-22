"""Cytoid storyboard domain model.

Known object/state properties are explicit. ``extra`` dictionaries preserve
newer Cytoid properties, commits and third-party extensions without data loss.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .common import Coordinate, RichText


@dataclass
class StoryboardState:
    time: Optional[float] = None
    relative_time: Optional[float] = None
    add_time: Optional[float] = None
    easing: Optional[str] = None
    destroy: Optional[bool] = None
    opacity: Optional[float] = None
    x: Optional[Coordinate] = None
    y: Optional[Coordinate] = None
    z: Optional[Coordinate] = None
    rot_x: Optional[float] = None
    rot_y: Optional[float] = None
    rot_z: Optional[float] = None
    scale: Optional[float] = None
    scale_x: Optional[float] = None
    scale_y: Optional[float] = None
    pivot_x: Optional[float] = None
    pivot_y: Optional[float] = None
    width: Optional[Coordinate] = None
    height: Optional[Coordinate] = None
    fill_width: Optional[bool] = None
    layer: Optional[int] = None
    order: Optional[int] = None
    text: Optional[str] = None
    color: Optional[str] = None
    size: Optional[int] = None
    align: Optional[str] = None
    letter_spacing: Optional[float] = None
    font_weight: Optional[str] = None
    font: Optional[str] = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class StoryboardText:
    initial: StoryboardState
    id: Optional[str] = None
    target_id: Optional[str] = None
    parent_id: Optional[str] = None
    states: list[StoryboardState] = field(default_factory=list)
    note: Any = None
    extra: dict[str, Any] = field(default_factory=dict)

    def rich_text(self) -> RichText:
        # The actual parser lives in formats.rich_text; this method intentionally
        # returns the raw value only through the parser to avoid a model/UI dependency.
        raise NotImplementedError("Use StoryboardParser to decode rich text")


@dataclass
class StoryboardDocument:
    texts: list[StoryboardText] = field(default_factory=list)
    templates: dict[str, Any] = field(default_factory=dict)
    sprites: list[dict[str, Any]] = field(default_factory=list)
    lines: list[dict[str, Any]] = field(default_factory=list)
    videos: list[dict[str, Any]] = field(default_factory=list)
    controllers: list[dict[str, Any]] = field(default_factory=list)
    note_controllers: list[dict[str, Any]] = field(default_factory=list)
    triggers: list[dict[str, Any]] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)
    source_path: Optional[Path] = None
    warnings: list[str] = field(default_factory=list)
