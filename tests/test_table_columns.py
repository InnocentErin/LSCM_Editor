from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from subtitle_studio.models.common import RichText, SubtitleItem
from subtitle_studio.services.session import DocumentSession
from subtitle_studio.services.validation import validate_items
from subtitle_studio.ui.batch import select_rows
from subtitle_studio.ui.main_window import COLUMNS, FIELD_COLUMNS, MainWindow


def _session():
    items = [
        SubtitleItem(uid="a", rich_text=RichText.from_plain("甲"), start=0, end=1,
                     letter_spacing=1.5, layer=1, order=42),
        SubtitleItem(uid="b", rich_text=RichText.from_plain("乙"), start=2, end=3),
        SubtitleItem(uid="c", rich_text=RichText.from_plain("丙"), start=4, end=5),
    ]
    return DocumentSession("storyboard", object(), items)


class TableColumnTests(unittest.TestCase):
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

    def test_column_order_and_mapping(self):
        self.assertEqual(COLUMNS[3:7], ["大小", "字距", "图层", "顺序"])
        self.assertEqual(COLUMNS[7], "起始时间")
        self.assertEqual(FIELD_COLUMNS[4], "letter_spacing")
        self.assertEqual(FIELD_COLUMNS[5], "layer")
        self.assertEqual(FIELD_COLUMNS[6], "order")
        self.assertEqual(FIELD_COLUMNS[7], "start")
        self.assertEqual(self.window.table.columnCount(), 11)

    def test_new_columns_display_values(self):
        self.assertEqual(self.window.table.item(0, 4).text(), "1.500")
        self.assertEqual(self.window.table.item(0, 5).text(), "1")
        self.assertEqual(self.window.table.item(0, 6).text(), "42")

    def test_edit_letter_spacing_syncs_panel(self):
        self.window.table.item(0, 4).setText("2.5")
        self.assertEqual(self.window.session.items[0].letter_spacing, 2.5)
        self.assertEqual(self.window.properties.spacing.value(), 2.5)

    def test_edit_layer_and_order(self):
        self.window.table.item(0, 5).setText("2")
        self.assertEqual(self.window.session.items[0].layer, 2)
        self.assertEqual(self.window.properties.layer.value(), 2)
        self.window.table.item(0, 6).setText("-7")
        self.assertEqual(self.window.session.items[0].order, -7)
        self.assertEqual(self.window.properties.order.value(), -7)

    def test_batch_edit_new_column_applies_to_all_selected(self):
        select_rows(self.window.table, [0, 2])
        self.window.table.item(0, 5).setText("0")
        self.assertEqual([item.layer for item in self.window.session.items], [0, 2, 0])

    def test_validation_rejects_out_of_range_values(self):
        bad = SubtitleItem(
            uid="x", rich_text=RichText.from_plain("x"), start=0, end=1,
            letter_spacing=5000.0, layer=9, order=999999999,
        )
        fields = {issue.field for issue in validate_items([bad], "storyboard")}
        self.assertIn("letter_spacing", fields)
        self.assertIn("layer", fields)
        self.assertIn("order", fields)


if __name__ == "__main__":
    unittest.main()
