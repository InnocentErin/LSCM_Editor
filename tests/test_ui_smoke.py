from __future__ import annotations

import os
from pathlib import Path
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from subtitle_studio.formats.chart import chart_items, parse_chart
from subtitle_studio.formats.storyboard import parse_storyboard, storyboard_items
from subtitle_studio.models.common import RichText, SubtitleItem
from subtitle_studio.services.session import DocumentSession
from subtitle_studio.ui.main_window import MainWindow
from subtitle_studio.ui.widgets import RICH_ROLE, RichTextCellEditor

ROOT = Path(__file__).resolve().parents[1]


class UiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_window_table_and_color_edit(self):
        window = MainWindow()
        chart = parse_chart(ROOT / "example" / "GLITCH.json")
        window.session = DocumentSession("chart", chart, chart_items(chart), chart.source_path)
        window.refresh_all()
        self.assertEqual(window.table.columnCount(), 11)
        self.assertEqual(window.table.rowCount(), 2)  # one message + trailing add row
        self.assertEqual(window.table.item(0, 1).data(RICH_ROLE).plain_text, "我们遇到什么困难")
        window.apply_color("#00FFD1", False, [0])
        self.assertEqual(window.session.items[0].rich_text.runs[0].color, "#00FFD1")
        self.assertTrue(window.session.can_undo)
        window.session.dirty = False
        window.close()

    def test_character_blocks_apply_to_multiple_and_undo(self):
        window = MainWindow()
        items = [SubtitleItem(uid="a", rich_text=RichText.from_plain("甲乙丙丁", "#FFFFFF"), start=0, end=1)]
        window.session = DocumentSession("storyboard", object(), items)
        window.refresh_all([0])
        original = window.session.items[0].rich_text
        window.apply_color("#FFD166", False, [0, 2])
        self.assertEqual([(run.text, run.color) for run in window.session.items[0].rich_text.runs], [
            ("甲", "#FFD166"), ("乙", "#FFFFFF"), ("丙", "#FFD166"), ("丁", "#FFFFFF"),
        ])
        self.assertTrue(window.session.can_undo)
        window.session.undo()
        self.assertEqual(window.session.items[0].rich_text, original)
        window.session.dirty = False
        window.close()

    def test_color_panel_emits_selected_blocks(self):
        window = MainWindow()
        items = [SubtitleItem(uid="a", rich_text=RichText.from_plain("甲乙丙丁", "#FFFFFF"), start=0, end=1)]
        window.session = DocumentSession("storyboard", object(), items)
        window.refresh_all([0])
        window.colors.whole.setChecked(False)
        window.colors.blocks.select_blocks([1, 3])
        self.assertEqual(window.colors.blocks.selected_indices(), [1, 3])
        emitted = []
        window.colors.colorRequested.connect(
            lambda color, whole, indices: emitted.append((color, whole, indices))
        )
        window.colors._request("#00FFD1")
        self.assertEqual(emitted, [("#00FFD1", False, [1, 3])])
        window.session.dirty = False
        window.close()

    def test_cell_editor_roundtrip(self):
        chart = parse_chart(ROOT / "example" / "GLITCH.json")
        rich = chart_items(chart)[0].rich_text
        editor = RichTextCellEditor()
        editor.set_rich_text(rich, "#FF0000")
        result = editor.to_rich_text()
        self.assertEqual(result.plain_text, rich.plain_text)
        self.assertEqual(result.runs[0].color, "#FFB7B7")

    def test_conversion_actions_are_bidirectional(self):
        window = MainWindow()
        storyboard = parse_storyboard(ROOT / "example" / "GLITCH_storyboard.json")
        window.session = DocumentSession("storyboard", storyboard, storyboard_items(storyboard), storyboard.source_path)
        window.refresh_all()
        self.assertFalse(window.storyboard_action.isEnabled())
        self.assertTrue(window.chart_action.isEnabled())
        self.assertTrue(window.save_action.isEnabled())

        chart = parse_chart(ROOT / "example" / "GLITCH.json")
        window.session = DocumentSession("chart", chart, chart_items(chart), chart.source_path)
        window.refresh_all()
        self.assertTrue(window.storyboard_action.isEnabled())
        self.assertFalse(window.chart_action.isEnabled())
        window.session.dirty = False
        window.close()


if __name__ == "__main__":
    unittest.main()
