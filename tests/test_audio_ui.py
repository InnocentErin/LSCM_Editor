from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QTableWidget

from subtitle_studio.models.common import RichText, SubtitleItem
from subtitle_studio.ui.audio import AudioControls, AudioTimelineWidget


def _item(uid: str, start: float, end=None) -> SubtitleItem:
    return SubtitleItem(uid=uid, rich_text=RichText.from_plain(uid), start=start, end=end)


class AudioControlsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_initial_state_disables_transport(self):
        controls = AudioControls()
        self.assertFalse(controls.play_button.isEnabled())
        self.assertFalse(controls.pause_button.isEnabled())
        self.assertFalse(controls.return_button.isEnabled())

    def test_loaded_enables_transport(self):
        controls = AudioControls()
        controls.set_loaded(True)
        self.assertTrue(controls.play_button.isEnabled())
        self.assertTrue(controls.return_button.isEnabled())

    def test_playing_swaps_play_and_pause(self):
        controls = AudioControls()
        controls.set_loaded(True)
        controls.set_playing(True)
        self.assertFalse(controls.play_button.isEnabled())
        self.assertTrue(controls.pause_button.isEnabled())

    def test_time_label_is_millisecond_precision(self):
        controls = AudioControls()
        controls.set_frame(12.3456, 100.0)
        self.assertEqual(controls.time_label.text(), "12.346 / 100.000")

    def test_active_state_marks_current_mode(self):
        controls = AudioControls()
        controls.set_loaded(True)
        controls.set_playing(True)
        self.assertTrue(controls.play_button.property("active"))
        self.assertFalse(controls.pause_button.property("active"))
        controls.set_playing(False)
        self.assertFalse(controls.play_button.property("active"))
        self.assertTrue(controls.pause_button.property("active"))

    def test_no_audio_has_no_active_state(self):
        controls = AudioControls()
        self.assertFalse(controls.play_button.property("active"))
        self.assertFalse(controls.pause_button.property("active"))

    def test_transport_icons_are_visible_vectors(self):
        controls = AudioControls()
        for button in (
            controls.play_button, controls.pause_button, controls.return_button,
            controls.stop_button, controls.replay_button,
        ):
            icon = button.icon()
            self.assertFalse(icon.isNull())
            image = icon.pixmap(16, 16).toImage()
            self.assertTrue(
                any(image.pixelColor(x, y).alpha() > 0 for x in range(16) for y in range(16)),
                "transport icon should contain visible pixels",
            )


class AudioTimelineWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.table = QTableWidget(3, 8)
        self.timeline = AudioTimelineWidget(self.table)
        self.timeline.resize(76, 420)

    def test_set_items_builds_layout(self):
        self.timeline.set_items([_item("a", 1, end=3), _item("b", 2, end=4)])
        self.assertEqual(len(self.timeline._layout.blocks), 2)
        self.assertEqual(self.timeline._layout.lane_count, 2)

    def test_time_and_y_roundtrip(self):
        self.timeline.set_items([_item("a", 0, end=10)])
        self.timeline._duration = 10.0
        y = self.timeline._y_for_time(5.0)
        self.assertAlmostEqual(self.timeline._time_at_y(y), 5.0, places=2)

    def test_set_frame_updates_position(self):
        self.timeline.set_items([_item("a", 0, end=10)])
        self.timeline.set_frame(3.25, 10.0)
        self.assertAlmostEqual(self.timeline._position, 3.25)
        self.assertAlmostEqual(self.timeline._duration, 10.0)

    def test_repaint_does_not_raise(self):
        self.timeline.set_items([_item("a", 1, end=3)])
        self.timeline.set_loaded(True)
        self.timeline.set_frame(1.5, 10.0)
        self.timeline.grab()

    def test_block_intensity_follows_playback(self):
        self.timeline.set_items([_item("a", 1, end=3)])
        self.timeline.set_loaded(True)
        self.timeline.set_frame(2.0, 10.0)
        self.assertAlmostEqual(self.timeline._intensity[0], 1.0)

    def test_block_intensity_respects_fade_in(self):
        faded = SubtitleItem(
            uid="f", rich_text=RichText.from_plain("f"), start=1, end=3, fade_in=1.0,
        )
        self.timeline.set_items([faded])
        self.timeline.set_loaded(True)
        self.timeline.set_frame(1.5, 10.0)
        self.assertAlmostEqual(self.timeline._intensity[0], 0.5)

    def test_block_intensity_zero_outside_interval(self):
        self.timeline.set_items([_item("a", 1, end=3)])
        self.timeline.set_loaded(True)
        self.timeline.set_frame(5.0, 10.0)
        self.assertEqual(self.timeline._intensity[0], 0.0)


if __name__ == "__main__":
    unittest.main()
