from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from subtitle_studio.models.chart import ChartDocument, Tempo
from subtitle_studio.models.common import RichText, SubtitleItem
from subtitle_studio.services.persistence import save_session
from subtitle_studio.services.session import DocumentSession
from subtitle_studio.services.validation import ValidationException


class SessionTests(unittest.TestCase):
    def setUp(self):
        item = SubtitleItem(uid="one", rich_text=RichText.from_plain("原文"), start=1, end=2)
        self.session = DocumentSession("storyboard", object(), [item])

    def test_invalid_edit_rolls_back_without_history(self):
        with self.assertRaises(ValidationException):
            self.session.apply("非法文字", lambda items: setattr(items[0], "rich_text", RichText.from_plain("<bad>")))
        self.assertEqual(self.session.items[0].text, "原文")
        self.assertFalse(self.session.can_undo)

    def test_undo_stack_is_limited_to_25(self):
        for index in range(30):
            self.session.apply(f"step {index}", lambda items, value=index + 1: setattr(items[0], "size", value))
        self.assertEqual(len(self.session._undo), 25)
        for _ in range(25):
            self.session.undo()
        self.assertEqual(self.session.items[0].size, 5)
        self.assertFalse(self.session.can_undo)

    def test_no_disk_write_until_explicit_save(self):
        chart = ChartDocument(tempos=[Tempo(0, 500000)])
        item = SubtitleItem(uid="one", rich_text=RichText.from_plain("消息"), start=1)
        session = DocumentSession("chart", chart, [item])
        session.apply("改文字", lambda items: setattr(items[0], "rich_text", RichText.from_plain("新消息")))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "output.json"
            self.assertFalse(path.exists())
            save_session(session, path)
            self.assertTrue(path.exists())
            self.assertIn("新消息", path.read_text(encoding="utf-8"))
    def test_invalid_save_does_not_create_file(self):
        chart = ChartDocument(tempos=[Tempo(0, 500000)])
        items = [
            SubtitleItem(uid="a", rich_text=RichText.from_plain("甲"), start=1),
            SubtitleItem(uid="b", rich_text=RichText.from_plain("乙"), start=1),
        ]
        session = DocumentSession("chart", chart, items)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.json"
            with self.assertRaises(ValidationException):
                save_session(session, path)
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
