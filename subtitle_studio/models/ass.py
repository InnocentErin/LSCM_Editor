"""Advanced SubStation Alpha (.ass) subtitle domain model.

ASS separates visual style from timing: every event references a named style,
and the ``[Script Info]`` section carries document-level key/value metadata.
Standardized style and event fields are explicit; unrecognized columns are kept
in ``extra`` so newer ASS variants survive a round trip without data loss.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class AssStyle:
    """A named ``Style:`` line from the ``[V4+ Styles]`` section."""

    name: str
    fontname: str = "Arial"
    fontsize: int = 40
    primary_color: str = "#FFFFFF"
    secondary_color: str = "#000000"
    outline_color: str = "#000000"
    back_color: str = "#000000"
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike_out: bool = False
    scale_x: float = 100.0
    scale_y: float = 100.0
    spacing: float = 0.0
    angle: float = 0.0
    border_style: int = 1
    outline: float = 2.0
    shadow: float = 0.0
    alignment: int = 2
    margin_l: int = 10
    margin_r: int = 10
    margin_v: int = 10
    encoding: int = 1
    extra: dict[str, str] = field(default_factory=dict)


@dataclass
class AssEvent:
    """A ``Dialogue:`` or ``Comment:`` line from the ``[Events]`` section."""

    layer: int
    start: float
    end: float
    style_name: str
    name: str = ""
    margin_l: int = 0
    margin_r: int = 0
    margin_v: int = 0
    effect: str = ""
    text: str = ""
    is_comment: bool = False
    extra: dict[str, str] = field(default_factory=dict)


@dataclass
class AssDocument:
    info: dict[str, str] = field(default_factory=dict)
    styles: dict[str, AssStyle] = field(default_factory=dict)
    events: list[AssEvent] = field(default_factory=list)
    source_path: Optional[Path] = None
    warnings: list[str] = field(default_factory=list)
