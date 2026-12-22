"""Structural row operations shared by the desktop table.

The table is always displayed sorted by start time (stable).  Instead of
re-sorting the whole list after every single edit, this module keeps the
sorted invariant and updates it with localized moves:

- an item whose start time did not move keeps its position (O(1) fast path);
- an item whose start time changed is repositioned with a binary search
  (O(log n) search + O(n) shift for the contiguous list);
- a full stable sort runs only when the structure changes wholesale
  (import, undo/redo restore, or a multi-row start edit).

Delete / copy / insert are O(n) list shifts, which is optimal for a contiguous
array and avoids any re-sort.  This keeps numbering (``row + 1``) cheap: the
number is derived from the sorted position, never stored separately.
"""
from __future__ import annotations

import copy
from bisect import bisect_right
from typing import Optional

from ..models.common import RichText, SubtitleItem

DEFAULT_POSITION = (0, -180)
DEFAULT_SIZE = 40


def ensure_sorted(items: list[SubtitleItem]) -> None:
    """Stable in-place sort by start time (ties keep their current order)."""
    items.sort(key=lambda item: item.start)


def is_sorted(items: list[SubtitleItem]) -> bool:
    return all(items[i].start <= items[i + 1].start for i in range(len(items) - 1))


def reorder_item(items: list[SubtitleItem], index: int) -> int:
    """Reposition one item after its ``start`` changed.

    Returns the item's new index.  When the neighbours already satisfy the
    sort order this is an O(1) no-op; otherwise the item is moved to the last
    position among items sharing its start (stable).
    """
    start = items[index].start
    last = len(items) - 1
    if (index == 0 or items[index - 1].start <= start) and (
        index == last or start <= items[index + 1].start
    ):
        return index
    item = items.pop(index)
    position = bisect_right([candidate.start for candidate in items], start)
    items.insert(position, item)
    return position


def insert_below(items: list[SubtitleItem], index: int, new_item: SubtitleItem) -> None:
    """Insert ``new_item`` directly below ``items[index]``, preserving sort order."""
    items.insert(index + 1, new_item)


def insert_above(items: list[SubtitleItem], index: int, new_item: SubtitleItem) -> None:
    """Insert ``new_item`` directly above ``items[index]``, preserving sort order."""
    items.insert(index, new_item)


def new_uid(kind: str, items: list[SubtitleItem]) -> str:
    """A uid unique within ``items`` for a freshly created element."""
    existing = {item.uid for item in items}
    counter = 1
    while f"{kind}-new-{counter}" in existing:
        counter += 1
    return f"{kind}-new-{counter}"


def duplicate_item(item: SubtitleItem, uid: str) -> SubtitleItem:
    """Deep-copy an element with a fresh uid and no source-mapping metadata.

    ``extra`` is cleared so storyboard/chart exporters treat the copy as a brand
    new object instead of trying to round-trip the original source element.
    """
    new_item = copy.deepcopy(item)
    new_item.uid = uid
    new_item.extra = {}
    return new_item


def make_item(kind: str, items: list[SubtitleItem], inherit: Optional[SubtitleItem] = None) -> SubtitleItem:
    """A blank element for the ``+`` add button.

    Position/size use the format-neutral defaults; content is empty.  The four
    time fields inherit from ``inherit`` (the previous element) or default to
    zero when there is no previous element.
    """
    uid = new_uid(kind, items)
    if inherit is None:
        return SubtitleItem(uid=uid, rich_text=RichText.from_plain(""), start=0.0, end=0.0)
    return SubtitleItem(
        uid=uid,
        rich_text=RichText.from_plain(""),
        start=inherit.start,
        fade_in=inherit.fade_in,
        fade_out=inherit.fade_out,
        end=inherit.end,
    )
