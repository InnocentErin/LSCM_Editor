from __future__ import annotations

from pathlib import Path
import unittest

from subtitle_studio.formats.chart import chart_items, items_to_chart, parse_chart
from subtitle_studio.formats.storyboard import items_to_storyboard, parse_storyboard, storyboard_items
from subtitle_studio.models.common import RichText, SubtitleItem
from subtitle_studio.services.conversion import (
    CHART_SOURCES, ENDLESS_SOURCES, STORYBOARD_SOURCES, StoryboardOptions,
    prepare_chart_items, prepare_storyboard_items,
)

ROOT = Path(__file__).resolve().parents[1]


class BidirectionalSourceSetTests(unittest.TestCase):
    def test_source_sets_cover_the_two_directions(self):
        self.assertEqual(STORYBOARD_SOURCES, {"lrc", "srt", "ass", "chart"})
        self.assertEqual(CHART_SOURCES, {"lrc", "srt", "ass", "storyboard"})
        self.assertEqual(ENDLESS_SOURCES, {"lrc", "chart"})


class ChartSourceStoryboardTests(unittest.TestCase):
    @staticmethod
    def item(start, text):
        return SubtitleItem(uid=text, rich_text=RichText.from_plain(text), start=start)

    def test_chart_source_completes_end_times_like_lrc(self):
        items = [self.item(1, "甲"), self.item(3, "乙"), self.item(5, "丙")]
        prepared = prepare_storyboard_items(
            items, "chart", StoryboardOptions(default_duration=2, next_line_gap=0.1)
        )
        self.assertEqual([item.end for item in prepared.items], [2.9, 4.9, 7.0])
        self.assertEqual(prepared.items[0].fade_in, 0.0)
        self.assertEqual(prepared.items[0].fade_out, 0.0)

    def test_chart_items_can_become_storyboard(self):
        chart = parse_chart(ROOT / "example" / "GLITCH.json")
        original = chart_items(chart)
        prepared = prepare_storyboard_items(original, "chart", StoryboardOptions())
        storyboard = items_to_storyboard(prepared.items)
        restored = storyboard_items(storyboard)
        self.assertEqual(len(restored), 1)
        self.assertEqual(restored[0].text, original[0].text)
        self.assertEqual(restored[0].color, original[0].color)


class StripToChartTests(unittest.TestCase):
    def test_only_start_text_and_color_survive(self):
        item = SubtitleItem(
            uid="s", rich_text=RichText.from_plain("你好"), color="#FF0000",
            x=10, y=20, size=60, start=1.25, fade_in=0.3, fade_out=0.4, end=3.0,
            align="upperLeft", font_weight="bold", letter_spacing=2.0,
            layer=5, order=7, extra={"source_id": "abc"},
        )
        kept = prepare_chart_items([item])[0]
        self.assertEqual(kept.text, "你好")
        self.assertEqual(kept.color, "#FF0000")
        self.assertEqual(kept.start, 1.25)
        self.assertIsNone(kept.end)
        self.assertEqual(kept.fade_in, 0.0)
        self.assertEqual(kept.fade_out, 0.0)
        self.assertEqual(kept.x, 0)
        self.assertEqual(kept.y, -180)
        self.assertEqual(kept.size, 20)
        self.assertEqual(kept.align, "middleCenter")
        self.assertEqual(kept.font_weight, "regular")
        self.assertEqual(kept.letter_spacing, 0.0)
        self.assertEqual(kept.layer, 2)
        self.assertEqual(kept.order, 100)
        self.assertEqual(kept.extra, {})


class StoryboardChartRoundTripTests(unittest.TestCase):
    def test_storyboard_to_chart_keeps_start_text_and_color(self):
        storyboard = parse_storyboard(ROOT / "example" / "GLITCH_storyboard.json")
        items = storyboard_items(storyboard)
        self.assertEqual(len(items), 1)
        restored = chart_items(items_to_chart(items))
        self.assertEqual(len(restored), 1)
        self.assertEqual(restored[0].text, items[0].text)
        self.assertEqual(restored[0].color, items[0].color)
        self.assertAlmostEqual(restored[0].start, items[0].start, places=2)


if __name__ == "__main__":
    unittest.main()
