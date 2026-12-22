from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from subtitle_studio.models.common import RichText, SubtitleItem
from subtitle_studio.services.calibration import GLOBAL_SCOPE, SELECTION_SCOPE
from subtitle_studio.services.properties import collect_bundle, encode_bundle
from subtitle_studio.services.session import DocumentSession
from subtitle_studio.ui.batch import select_rows
from subtitle_studio.ui.main_window import MainWindow


def _session():
    items = [
        SubtitleItem(uid="a", rich_text=RichText.from_plain("甲"), start=0, end=1),
        SubtitleItem(uid="b", rich_text=RichText.from_plain("乙"), start=2, end=3),
        SubtitleItem(uid="c", rich_text=RichText.from_plain("丙"), start=4, end=5),
    ]
    return DocumentSession("storyboard", object(), items)


class TableOpsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = MainWindow()
        self.window.session = _session()
        self.window.refresh_all()

    def tearDown(self):
        self.window.session.dirty = False
        self.window.close()

    def test_add_row_is_always_present(self):
        self.assertEqual(self.window.table.rowCount(), 4)  # 3 items + 1 add row
        self.assertEqual(self.window.table.item_count, 3)

    def test_add_row_present_without_session(self):
        window = MainWindow()
        self.assertEqual(window.table.rowCount(), 1)
        window.close()

    def test_delete_row(self):
        self.window._delete_rows([1])
        self.assertEqual([item.text for item in self.window.session.items], ["甲", "丙"])
        self.assertEqual(self.window.table.rowCount(), 3)
        self.window.session.undo()
        self.assertEqual([item.text for item in self.window.session.items], ["甲", "乙", "丙"])

    def test_copy_row(self):
        self.window._copy_row(0)
        self.assertEqual(len(self.window.session.items), 4)
        self.assertEqual(self.window.session.items[1].text, "甲")
        self.assertNotEqual(self.window.session.items[0].uid, self.window.session.items[1].uid)
        self.window.session.undo()
        self.assertEqual(len(self.window.session.items), 3)

    def test_insert_below_and_above(self):
        self.window._insert_below(0)
        self.assertEqual(self.window.session.items[1].text, "甲")
        self.window.session.undo()
        self.window._insert_above(0)
        self.assertEqual(self.window.session.items[0].text, "甲")
        self.window.session.undo()
        self.assertEqual(len(self.window.session.items), 3)

    def test_add_element_inherits_times(self):
        self.window._add_element()
        self.assertEqual(len(self.window.session.items), 4)
        last = self.window.session.items[-1]
        self.assertEqual(last.text, "")
        self.assertEqual(last.start, 4)
        self.assertEqual(last.end, 5)

    def test_paste_attributes(self):
        bundle = collect_bundle(
            SubtitleItem(uid="s", rich_text=RichText.from_plain("x"), size=77, start=0),
            ["size", "start"],
        )
        self.window._attr_bundle = bundle
        self.window._paste_attributes([2])
        by_uid = {item.uid: item for item in self.window.session.items}
        self.assertEqual(by_uid["c"].size, 77)
        self.assertEqual(by_uid["c"].start, 0)
        self.window.session.undo()
        self.assertEqual({item.uid for item in self.window.session.items}, {"a", "b", "c"})

    def test_paste_value_recognises_marker(self):
        bundle = collect_bundle(SubtitleItem(uid="s", rich_text=RichText.from_plain("x"), size=99), ["size"])
        QApplication.clipboard().setText(encode_bundle(bundle))
        self.window._paste_value(2, 3)  # size column
        self.assertEqual(self.window.session.items[2].size, 99)

    def test_paste_plain_value(self):
        select_rows(self.window.table, [1])
        QApplication.clipboard().setText("改过的文字")
        self.window._paste_value(1, 1)
        self.assertEqual(self.window.session.items[1].text, "改过的文字")

    def test_delay_calibration_global(self):
        self.window._apply_delay(1.0, GLOBAL_SCOPE, [])
        self.assertEqual([item.start for item in self.window.session.items], [1, 3, 5])
        self.window.session.undo()
        self.assertEqual([item.start for item in self.window.session.items], [0, 2, 4])

    def test_delay_calibration_selection_resorts(self):
        self.window._apply_delay(10.0, SELECTION_SCOPE, [0])
        self.assertEqual([item.uid for item in self.window.session.items], ["b", "c", "a"])
        self.assertEqual(self.window.session.items[-1].start, 10)
        self.window.session.undo()
        self.assertEqual([item.uid for item in self.window.session.items], ["a", "b", "c"])

    def test_delay_calibration_zero_is_noop(self):
        self.window._apply_delay(0.0, GLOBAL_SCOPE, [])
        self.assertEqual([item.start for item in self.window.session.items], [0, 2, 4])
        self.assertFalse(self.window.session.can_undo)


if __name__ == "__main__":
    unittest.main()
