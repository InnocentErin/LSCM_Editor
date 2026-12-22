from __future__ import annotations

import unittest

from subtitle_studio.models.chart import Tempo
from subtitle_studio.models.common import RichText, SubtitleItem
from subtitle_studio.services.conversion import StoryboardOptions, assign_storyboard_lanes, complete_lrc_times
from subtitle_studio.services.timebase import TempoMap
from subtitle_studio.services.validation import ValidationException, chart_conflicts, validate_items


class TimebaseTests(unittest.TestCase):
    def test_piecewise_tempo(self):
        tempo_map = TempoMap(480, [Tempo(0, 500000), Tempo(480, 250000)])
        self.assertAlmostEqual(tempo_map.to_seconds(480), 0.5)
        self.assertAlmostEqual(tempo_map.to_seconds(960), 0.75)
        self.assertEqual(tempo_map.to_tick(0.75), 960)
        self.assertEqual(tempo_map.to_tick(0.25), 240)


class ConversionTests(unittest.TestCase):
    @staticmethod
    def item(start, end=None, text="字"):
        return SubtitleItem(uid=text, rich_text=RichText.from_plain(text), start=start, end=end)

    def test_lrc_end_completion(self):
        items = complete_lrc_times([self.item(1), self.item(3), self.item(5)], StoryboardOptions(default_duration=2, next_line_gap=0.1))
        self.assertEqual([item.end for item in items], [2.9, 4.9, 7.0])

    def test_overlap_lanes_and_chart_conflict(self):
        first, second = self.item(1, 3, "甲"), self.item(2, 4, "乙")
        self.assertEqual(chart_conflicts([first, second]), [(0, 1)])
        converted, count = assign_storyboard_lanes([first, second], StoryboardOptions())
        self.assertEqual(count, 1)
        self.assertEqual((converted[0].y, converted[1].y), (140, -140))

    def test_three_simultaneous_subtitles_rejected(self):
        items = [self.item(0, 3, str(index)) for index in range(3)]
        with self.assertRaises(ValidationException):
            assign_storyboard_lanes(items, StoryboardOptions())

    def test_forbidden_characters_and_time_order(self):
        item = self.item(1, 2, "甲")
        item.rich_text = RichText.from_plain("bad</color>")
        issues = validate_items([item], "storyboard")
        self.assertTrue(any(issue.field == "content" for issue in issues))
        item.rich_text = RichText.from_plain("逗号,不行")
        self.assertTrue(any(issue.field == "content" for issue in validate_items([item], "chart")))


if __name__ == "__main__":
    unittest.main()
