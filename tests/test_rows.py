from __future__ import annotations

import unittest

from subtitle_studio.models.common import RichText, SubtitleItem
from subtitle_studio.services.rows import (
    duplicate_item, ensure_sorted, insert_above, insert_below, is_sorted,
    make_item, new_uid, reorder_item,
)


def _item(uid: str, start: float) -> SubtitleItem:
    return SubtitleItem(uid=uid, rich_text=RichText.from_plain(uid), start=start, end=start + 1)


class OrderingTests(unittest.TestCase):
    def test_ensure_sorted_is_stable(self):
        items = [_item("a", 2), _item("b", 1), _item("c", 2)]
        ensure_sorted(items)
        self.assertEqual([item.uid for item in items], ["b", "a", "c"])

    def test_reorder_item_fast_path_keeps_index(self):
        items = [_item("a", 1), _item("b", 2), _item("c", 3)]
        items[1].start = 2.5
        self.assertEqual(reorder_item(items, 1), 1)
        self.assertTrue(is_sorted(items))

    def test_reorder_item_moves_item(self):
        items = [_item("a", 1), _item("b", 2), _item("c", 3)]
        items[0].start = 4
        self.assertEqual(reorder_item(items, 0), 2)
        self.assertEqual([item.uid for item in items], ["b", "c", "a"])

    def test_reorder_item_moves_backwards(self):
        items = [_item("a", 1), _item("b", 2), _item("c", 3)]
        items[2].start = 0
        self.assertEqual(reorder_item(items, 2), 0)
        self.assertEqual([item.uid for item in items], ["c", "a", "b"])

    def test_insert_below_and_above_keep_sort(self):
        items = [_item("a", 1), _item("b", 2)]
        insert_below(items, 0, _item("copy", 1))
        self.assertEqual([item.uid for item in items], ["a", "copy", "b"])
        insert_above(items, 2, _item("above", 2))
        self.assertEqual([item.uid for item in items], ["a", "copy", "above", "b"])


class DuplicateAndFactoryTests(unittest.TestCase):
    def test_duplicate_gets_fresh_uid_and_clears_extra(self):
        source = SubtitleItem(uid="src", rich_text=RichText.from_plain("正文"), start=1, extra={"source_id": "x"})
        copy = duplicate_item(source, "new-uid")
        self.assertEqual(copy.uid, "new-uid")
        self.assertEqual(copy.text, "正文")
        self.assertEqual(copy.start, 1)
        self.assertEqual(copy.extra, {})

    def test_new_uid_avoids_collisions(self):
        items = [_item("lrc-new-1", 1), _item("lrc-new-2", 2)]
        self.assertEqual(new_uid("lrc", items), "lrc-new-3")

    def test_make_item_inherits_times(self):
        previous = SubtitleItem(uid="p", rich_text=RichText.from_plain("x"), start=2, fade_in=0.5, fade_out=0.3, end=4)
        new_item = make_item("srt", [previous], inherit=previous)
        self.assertEqual(new_item.text, "")
        self.assertEqual(new_item.start, 2)
        self.assertEqual(new_item.fade_in, 0.5)
        self.assertEqual(new_item.fade_out, 0.3)
        self.assertEqual(new_item.end, 4)

    def test_make_item_without_previous_is_zero(self):
        new_item = make_item("srt", [])
        self.assertEqual(new_item.text, "")
        self.assertEqual(new_item.start, 0.0)
        self.assertEqual(new_item.end, 0.0)


if __name__ == "__main__":
    unittest.main()
