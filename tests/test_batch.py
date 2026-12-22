from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from subtitle_studio.models.chart import ChartDocument, Tempo
from subtitle_studio.models.common import RichText, SubtitleItem
from subtitle_studio.services.session import DocumentSession
from subtitle_studio.services.validation import ValidationException
from subtitle_studio.ui.batch import apply_to_rows, select_rows, selected_rows, target_rows
from subtitle_studio.ui.main_window import MainWindow


def _make_storyboard_session():
    items = [
        SubtitleItem(uid="a", rich_text=RichText.from_plain("甲"), start=0, end=1),
        SubtitleItem(uid="b", rich_text=RichText.from_plain("乙"), start=2, end=3),
        SubtitleItem(uid="c", rich_text=RichText.from_plain("丙"), start=4, end=5),
    ]
    return DocumentSession("storyboard", object(), items), items


class BatchApplyTests(unittest.TestCase):
    def test_apply_to_rows_mutates_every_target_as_one_step(self):
        session, _ = _make_storyboard_session()
        apply_to_rows(session, "批量字号", [0, 2], lambda items, row: setattr(items[row], "size", 99))
        self.assertEqual([item.size for item in session.items], [99, 40, 99])
        session.undo()
        self.assertEqual([item.size for item in session.items], [40, 40, 40])

    def test_batch_conflict_rejects_whole_batch(self):
        chart = ChartDocument(tempos=[Tempo(0, 500000)])
        items = [
            SubtitleItem(uid="a", rich_text=RichText.from_plain("甲"), start=1),
            SubtitleItem(uid="b", rich_text=RichText.from_plain("乙"), start=3),
        ]
        session = DocumentSession("chart", chart, items)
        with self.assertRaises(ValidationException):
            apply_to_rows(session, "批量起点", [0, 1], lambda items, row: setattr(items[row], "start", 0))
        self.assertEqual(items[0].start, 1)
        self.assertEqual(items[1].start, 3)
        self.assertFalse(session.can_undo)


class BatchSelectionUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = MainWindow()
        self.session, self.items = _make_storyboard_session()
        self.window.session = self.session
        self.window.refresh_all()

    def tearDown(self):
        self.window.session.dirty = False
        self.window.close()

    def test_select_and_target_rows(self):
        select_rows(self.window.table, [0, 2])
        self.assertEqual(selected_rows(self.window.table), [0, 2])
        self.assertEqual(target_rows(self.window.table, len(self.session.items)), [0, 2])

    def test_selection_survives_refresh(self):
        select_rows(self.window.table, [0, 2])
        self.window.refresh_all([0, 2])
        self.assertEqual(selected_rows(self.window.table), [0, 2])

    def test_property_batch_applies_to_all_selected(self):
        select_rows(self.window.table, [0, 2])
        self.window.apply_property("size", 60)
        self.assertEqual([item.size for item in self.session.items], [60, 40, 60])
        self.assertEqual(selected_rows(self.window.table), [0, 2])
        self.window.session.undo()
        self.assertEqual([item.size for item in self.session.items], [40, 40, 40])

    def test_color_batch_applies_to_all_selected(self):
        select_rows(self.window.table, [0, 2])
        self.window.apply_color("#00FFD1", True, 0)
        self.assertEqual([item.color for item in self.session.items], ["#00FFD1", "#FFFFFF", "#00FFD1"])

    def test_single_selection_keeps_previous_behavior(self):
        select_rows(self.window.table, [1])
        self.window.apply_property("size", 72)
        self.assertEqual([item.size for item in self.session.items], [40, 72, 40])


if __name__ == "__main__":
    unittest.main()
