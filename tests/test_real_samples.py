from __future__ import annotations

from pathlib import Path
import unittest

from subtitle_studio.formats.chart import chart_items, chart_to_dict, items_to_chart, parse_chart
from subtitle_studio.formats.storyboard import items_to_storyboard, parse_storyboard, storyboard_items, storyboard_to_dict
from subtitle_studio.models.common import RichText, SubtitleItem

ROOT = Path(__file__).resolve().parents[1]


class RealSampleTests(unittest.TestCase):
    def test_chart_sample_preserves_notes_and_rich_colors(self):
        chart = parse_chart(ROOT / "example" / "GLITCH.json")
        items = chart_items(chart)
        self.assertEqual(len(items), 1)
        self.assertAlmostEqual(items[0].start, 1.333332, places=5)
        self.assertGreater(len(items[0].rich_text.runs), 3)
        exported = chart_to_dict(items_to_chart(items, chart))
        self.assertEqual(len(exported["note_list"]), len(chart.notes))
        self.assertIn("<color=#FFB7B7>", exported["event_order_list"][0]["event_list"][0]["args"])

    def test_storyboard_sample_preserves_target_controller_and_animation(self):
        storyboard = parse_storyboard(ROOT / "example" / "GLITCH_storyboard.json")
        items = storyboard_items(storyboard)
        original_states = storyboard.texts[0].states
        exported = storyboard_to_dict(items_to_storyboard(items, storyboard))
        self.assertEqual(len(exported["texts"]), 2)
        self.assertEqual(exported["texts"][1]["target_id"], "eventText_0_0")
        self.assertEqual(len(exported["texts"][0]["states"]), len(original_states))
        self.assertIn("chartBackup", exported)

    def test_instant_and_faded_storyboard_keyframes(self):
        instant = SubtitleItem(uid="i", rich_text=RichText.from_plain("瞬隐"), start=1, end=2)
        faded = SubtitleItem(uid="f", rich_text=RichText.from_plain("淡变"), start=3, end=5, fade_in=0.2, fade_out=0.4)
        raw = storyboard_to_dict(items_to_storyboard([instant, faded]))
        self.assertEqual(raw["texts"][0]["states"][-1]["time"], 2.0001)
        self.assertEqual(raw["texts"][0]["states"][-1]["opacity"], 0)
        self.assertEqual(raw["texts"][1]["opacity"], 0)
        self.assertAlmostEqual(raw["texts"][1]["states"][0]["time"], 3.2)
        self.assertAlmostEqual(raw["texts"][1]["states"][-1]["time"], 5.0)


if __name__ == "__main__":
    unittest.main()
