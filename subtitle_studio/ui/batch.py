"""Batch editing: route one edit to every selected row as a single transaction.

The desktop table supports extended selection (shift / ctrl + left click).  When
more than one row is selected, any edit initiated from the right-hand panels or
a table cell should reach *all* selected rows.  This module keeps that logic in
one place so it stays consistent and reusable:

- :func:`selected_rows` / :func:`target_rows` read the Qt selection.
- :func:`select_rows` restores a multi-row selection after a repaint.
- :func:`apply_to_rows` folds a per-row mutation into one undo step, so a batch
  edit validates and rolls back as a single unit.
"""
from __future__ import annotations

from typing import Callable, Sequence

from PySide6.QtCore import QItemSelection, QItemSelectionModel
from PySide6.QtWidgets import QTableWidget

from ..models.common import SubtitleItem
from ..services.session import DocumentSession

RowMutation = Callable[[list[SubtitleItem], int], None]


def selected_rows(table: QTableWidget) -> list[int]:
    """Distinct selected row indices, ascending and deduplicated."""
    return sorted({index.row() for index in table.selectionModel().selectedRows() if index.isValid()})


def target_rows(table: QTableWidget, item_count: int) -> list[int]:
    """Rows an edit should affect: every selected row, else the current row."""
    rows = [row for row in selected_rows(table) if 0 <= row < item_count]
    if rows:
        return rows
    current = table.currentRow()
    return [current] if 0 <= current < item_count else []


def select_rows(table: QTableWidget, rows: Sequence[int]) -> None:
    """Select the given rows, leaving the first one as the current cell."""
    table.clearSelection()
    valid = [row for row in rows if 0 <= row < table.rowCount()]
    if not valid:
        return
    model = table.model()
    selection = QItemSelection()
    for row in valid:
        index = model.index(row, 0)
        selection.select(index, index)
    selection_model = table.selectionModel()
    selection_model.select(
        selection,
        QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows,
    )
    selection_model.setCurrentIndex(
        model.index(valid[0], 0),
        QItemSelectionModel.NoUpdate,
    )


def apply_to_rows(
    session: DocumentSession,
    description: str,
    rows: Sequence[int],
    row_mutation: RowMutation,
) -> None:
    """Apply a per-row mutation to every target row as a single undo step."""
    def mutation(items: list[SubtitleItem]) -> None:
        for row in rows:
            row_mutation(items, row)
    session.apply(description, mutation)
