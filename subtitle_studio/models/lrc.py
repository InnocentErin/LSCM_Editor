"""LRC lyrics domain model."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .common import RichText


@dataclass
class LyricLine:
    start: float
    rich_text: RichText
    source_index: int = 0


@dataclass
class LrcDocument:
    lines: list[LyricLine] = field(default_factory=list)
    metadata: dict[str, str] = field(default_factory=dict)
    offset_ms: int = 0
    source_path: Optional[Path] = None
    warnings: list[str] = field(default_factory=list)
