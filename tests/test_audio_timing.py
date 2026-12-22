from __future__ import annotations

import unittest

from subtitle_studio.models.common import RichText, SubtitleItem
from subtitle_studio.services.audio_timing import (
    build_timeline_layout, item_display_end, playback_intensity, timeline_duration,
)


def _item(uid: str, start: float, end=None, fade_in=0.0, fade_out=0.0, color="#FFFFFF") -> SubtitleItem:
    return SubtitleItem(
        uid=uid, rich_text=RichText.from_plain(uid), start=start, end=end,
        fade_in=fade_in, fade_out=fade_out, color=color,
    )


class ItemDisplayEndTests(unittest.TestCase):
    def test_uses_stored_end(self):
        items = [_item("a", 1.0, end=3.0)]
        self.assertAlmostEqual(item_display_end(items, 0), 3.0)

    def test_chart_message_uses_next_distinct_start(self):
        items = [_item("a", 1.0), _item("b", 4.0), _item("c", 4.0)]
        self.assertAlmostEqual(item_display_end(items, 0), 4.0)

    def test_last_chart_message_uses_audio_duration(self):
        items = [_item("a", 1.0)]
        self.assertAlmostEqual(item_display_end(items, 0, 9.5), 9.5)

    def test_last_chart_message_falls_back_to_one_frame(self):
        items = [_item("a", 1.0)]
        end = item_display_end(items, 0, 0.0)
        self.assertGreater(end, 1.0)


class TimelineDurationTests(unittest.TestCase):
    def test_prefers_audio_duration(self):
        self.assertAlmostEqual(timeline_duration([_item("a", 0.0, end=2.0)], 30.0), 30.0)

    def test_uses_item_range_without_audio(self):
        items = [_item("a", 1.0, end=3.0), _item("b", 5.0, end=8.0)]
        self.assertAlmostEqual(timeline_duration(items, 0.0), 8.0)

    def test_empty_returns_one_second(self):
        self.assertAlmostEqual(timeline_duration([], 0.0), 1.0)


class TimelineLayoutTests(unittest.TestCase):
    def test_non_overlapping_single_lane(self):
        items = [_item("a", 0.0, end=1.0), _item("b", 2.0, end=3.0)]
        layout = build_timeline_layout(items, 3.0)
        self.assertEqual(layout.lane_count, 1)
        self.assertEqual(len(layout.blocks), 2)

    def test_overlapping_items_share_two_lanes(self):
        items = [
            _item("a", 0.0, end=2.0),
            _item("b", 1.0, end=3.0),
            _item("c", 4.0, end=5.0),
        ]
        layout = build_timeline_layout(items, 5.0)
        self.assertEqual(layout.lane_count, 2)
        by_row = {block.row: block.lane for block in layout.blocks}
        self.assertEqual(by_row[0], 0)
        self.assertEqual(by_row[1], 1)
        self.assertEqual(by_row[2], 0)


class PlaybackIntensityTests(unittest.TestCase):
    def test_outside_interval_is_zero(self):
        item = _item("a", 2.0, end=4.0)
        self.assertEqual(playback_intensity(item, 1.9, 4.0), 0.0)
        self.assertEqual(playback_intensity(item, 4.0, 4.0), 0.0)

    def test_fade_in_sustain_fade_out(self):
        item = _item("a", 0.0, end=10.0, fade_in=2.0, fade_out=3.0)
        self.assertAlmostEqual(playback_intensity(item, 0.0, 10.0), 0.0)
        self.assertAlmostEqual(playback_intensity(item, 1.0, 10.0), 0.5)
        self.assertAlmostEqual(playback_intensity(item, 2.0, 10.0), 1.0)
        self.assertAlmostEqual(playback_intensity(item, 6.0, 10.0), 1.0)
        self.assertAlmostEqual(playback_intensity(item, 8.5, 10.0), 0.5)
        self.assertAlmostEqual(playback_intensity(item, 9.9, 10.0), 0.1 / 3.0)

    def test_zero_fade_jumps_immediately(self):
        item = _item("a", 1.0, end=3.0)
        self.assertEqual(playback_intensity(item, 1.0, 3.0), 1.0)
        self.assertEqual(playback_intensity(item, 2.0, 3.0), 1.0)

    def test_missing_end_uses_display_end(self):
        item = _item("a", 0.0, fade_out=1.0)
        self.assertAlmostEqual(playback_intensity(item, 1.5, 2.0), 0.5)


if __name__ == "__main__":
    unittest.main()
