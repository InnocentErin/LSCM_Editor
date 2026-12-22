from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from subtitle_studio.formats.lrc import lyric_items, parse_lrc
from subtitle_studio.formats.srt import parse_srt, srt_items
from subtitle_studio.formats.rich_text import parse_rich_text, serialize_rich_text
from subtitle_studio.models.common import RichText, StyledRun


class FormatTests(unittest.TestCase):
    def test_lrc_multiple_timestamps_metadata_and_offset(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.lrc"
            path.write_text("[ar:测试]\n[offset:100]\n[00:01.00][00:03.50]第一句\n[01:02.250]第二句\n", encoding="utf-8")
            document = parse_lrc(path)
            self.assertEqual(document.metadata["ar"], "测试")
            self.assertEqual([line.start for line in document.lines], [1.1, 3.6, 62.35])
            self.assertEqual(len(lyric_items(document)), 3)

    def test_srt_rich_text_and_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.srt"
            path.write_text(
                "1\n00:00:01,000 --> 00:00:02,500 X1:10\n<font color=#ff0000>红</font><b>色</b>\n\n"
                "2\n00:00:03.000 --> 00:00:04.000\n第二句\n",
                encoding="utf-8",
            )
            document = parse_srt(path)
            items = srt_items(document)
            self.assertEqual(items[0].text, "红色")
            self.assertEqual(items[0].start, 1.0)
            self.assertEqual(items[0].end, 2.5)
            self.assertEqual(items[0].extra["srt_settings"], "X1:10")
            self.assertIn("<color=#FF0000>红</color>", serialize_rich_text(items[0].rich_text))
            self.assertIn("<b>色</b>", serialize_rich_text(items[0].rich_text))

    def test_rich_text_color_by_character(self):
        value = RichText.from_plain("甲乙丙", "#FFFFFF").with_color(1, 2, "#00FFD1")
        encoded = serialize_rich_text(value)
        self.assertEqual(parse_rich_text(encoded).plain_text, "甲乙丙")
        self.assertEqual(value.runs[1].color, "#00FFD1")

    def test_rich_text_color_multiple_characters(self):
        value = RichText.from_plain("甲乙丙丁", "#FFFFFF").with_colors_at([0, 2], "#FFD166")
        self.assertEqual([(run.text, run.color) for run in value.runs], [
            ("甲", "#FFD166"), ("乙", "#FFFFFF"), ("丙", "#FFD166"), ("丁", "#FFFFFF"),
        ])

    def test_rich_text_color_multiple_characters_ignores_invalid_and_empty(self):
        base = RichText.from_plain("甲乙", "#FFFFFF")
        self.assertEqual(base.with_colors_at([], "#FFD166"), base)
        self.assertEqual(base.with_colors_at([5], "#FFD166"), base)
        self.assertEqual(base.with_colors_at([-1], "#FFD166"), base)

    def test_rich_text_color_multiple_characters_preserves_other_style(self):
        value = RichText((StyledRun("甲", "#FFFFFF", bold=True), StyledRun("乙丙", "#FFFFFF")))
        result = value.with_colors_at([1], "#FFD166")
        self.assertTrue(result.runs[0].bold)
        self.assertEqual(result.runs[1].color, "#FFD166")
        self.assertFalse(result.runs[2].bold)


if __name__ == "__main__":
    unittest.main()
