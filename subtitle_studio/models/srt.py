"""SubRip subtitle domain model."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .common import RichText


@dataclass
class SrtCue:
    number: int
    start: float
    end: float
    rich_text: RichText
    settings: str = ""


@dataclass
class SrtDocument:
    cues: list[SrtCue] = field(default_factory=list)
    source_path: Optional[Path] = None
    warnings: list[str] = field(default_factory=list)
