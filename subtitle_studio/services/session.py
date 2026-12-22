"""In-memory document session with transactional edits and a 25-step undo stack."""
from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from ..models.common import SubtitleItem
from .rows import ensure_sorted
from .validation import ValidationException, validate_items


@dataclass
class _Snapshot:
    items: list[SubtitleItem]
    kind: str
    document: object
    source_path: Optional[Path]
    description: str


class DocumentSession:
    def __init__(self, kind: str, document: object, items: list[SubtitleItem], source_path: Path | None = None):
        self.kind = kind
        self.document = document
        self.items = list(items)
        ensure_sorted(self.items)
        self.source_path = source_path
        self.dirty = False
        self._undo: list[_Snapshot] = []
        self._redo: list[_Snapshot] = []

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def undo_description(self) -> str:
        return self._undo[-1].description if self._undo else ""

    def _snapshot(self, description: str) -> _Snapshot:
        return _Snapshot(copy.deepcopy(self.items), self.kind, copy.deepcopy(self.document), self.source_path, description)

    def _restore(self, snapshot: _Snapshot) -> None:
        self.items = copy.deepcopy(snapshot.items)
        self.kind = snapshot.kind
        self.document = copy.deepcopy(snapshot.document)
        self.source_path = snapshot.source_path
        self.dirty = True

    def apply(self, description: str, mutation: Callable[[list[SubtitleItem]], None]) -> None:
        candidate = copy.deepcopy(self.items)
        mutation(candidate)
        issues = validate_items(candidate, self.kind)
        if issues:
            raise ValidationException(issues)
        self._undo.append(self._snapshot(description))
        del self._undo[:-25]
        self._redo.clear()
        self.items = candidate
        self.dirty = True

    def convert(self, kind: str, document: object, items: list[SubtitleItem], description: str) -> None:
        issues = validate_items(items, kind)
        if issues:
            raise ValidationException(issues)
        self._undo.append(self._snapshot(description))
        del self._undo[:-25]
        self._redo.clear()
        self.kind = kind
        self.document = document
        self.items = copy.deepcopy(items)
        ensure_sorted(self.items)
        self.dirty = True

    def undo(self) -> str:
        if not self._undo:
            return ""
        current = self._snapshot("重做")
        snapshot = self._undo.pop()
        self._redo.append(current)
        self._restore(snapshot)
        return snapshot.description

    def redo(self) -> str:
        if not self._redo:
            return ""
        current = self._snapshot("撤销")
        snapshot = self._redo.pop()
        self._undo.append(snapshot)
        del self._undo[:-25]
        self._restore(current)
        return "重做"

    def mark_saved(self, path: Path) -> None:
        self.source_path = path
        self.dirty = False
