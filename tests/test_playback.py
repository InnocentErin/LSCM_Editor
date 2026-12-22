from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Signal
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QApplication

from subtitle_studio.services.playback import AudioPlaybackService


class FakePlayer(QObject):
    """Minimal QMediaPlayer stand-in so tests need no audio device."""

    durationChanged = Signal(int)
    positionChanged = Signal(int)
    playbackStateChanged = Signal(object)
    errorOccurred = Signal(object, str)
    mediaStatusChanged = Signal(object)

    def __init__(self):
        super().__init__()
        self._output = None
        self._source = None
        self.play_calls = 0
        self.pause_calls = 0
        self.stop_calls = 0
        self.position_ms = 0

    def setAudioOutput(self, output) -> None:
        self._output = output

    def setSource(self, source) -> None:
        self._source = source

    def play(self) -> None:
        self.play_calls += 1

    def pause(self) -> None:
        self.pause_calls += 1

    def stop(self) -> None:
        self.stop_calls += 1

    def setPosition(self, milliseconds: int) -> None:
        self.position_ms = milliseconds

    def errorString(self) -> str:
        return ""


class PlaybackServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.player = FakePlayer()
        self.service = AudioPlaybackService(player=self.player, output=QObject())
        self.service.load("/tmp/fake.mp3")
        self.player.durationChanged.emit(10_000)
        self.player.play_calls = 0
        self.player.pause_calls = 0
        self.player.stop_calls = 0

    def tearDown(self):
        self.service.shutdown()

    def test_load_marks_loaded_and_exposes_duration(self):
        self.assertTrue(self.service.has_audio)
        self.assertAlmostEqual(self.service.duration, 10.0)

    def test_play_and_pause(self):
        self.service.seek(2.0)
        self.service.play()
        self.assertTrue(self.service.is_playing)
        self.assertEqual(self.player.play_calls, 1)
        self.service.pause()
        self.assertFalse(self.service.is_playing)
        self.assertEqual(self.player.pause_calls, 1)

    def test_pause_and_return_to_play_start(self):
        self.service.seek(3.0)
        self.service.play()
        self.service.pause_and_return()
        self.assertFalse(self.service.is_playing)
        self.assertAlmostEqual(self.service.position, 3.0)

    def test_stop_returns_to_zero(self):
        self.service.seek(5.0)
        self.service.stop()
        self.assertAlmostEqual(self.service.position, 0.0)
        self.assertAlmostEqual(self.service.play_start, 0.0)

    def test_replay_plays_from_zero(self):
        self.service.seek(5.0)
        self.service.replay()
        self.assertTrue(self.service.is_playing)
        self.assertAlmostEqual(self.service.position, 0.0)

    def test_seek_clamps_to_duration(self):
        self.service.seek(99.0)
        self.assertAlmostEqual(self.service.position, 10.0)
        self.assertEqual(self.player.position_ms, 10_000)

    def test_toggle_pause_return(self):
        self.service.toggle_pause_return()
        self.assertTrue(self.service.is_playing)
        self.service.toggle_pause_return()
        self.assertFalse(self.service.is_playing)

    def test_position_frame_signal(self):
        seen = []
        self.service.positionFrame.connect(lambda p, d: seen.append((p, d)))
        self.service.seek(1.5)
        self.assertTrue(seen)
        self.assertAlmostEqual(seen[-1][0], 1.5)
        self.assertAlmostEqual(seen[-1][1], 10.0)

    def test_native_position_reanchors(self):
        self.service.play()
        self.player.positionChanged.emit(4_000)
        self.assertAlmostEqual(self.service.position, 4.0)

    def test_error_clears_loaded(self):
        self.player.errorOccurred.emit(QMediaPlayer.Error.FormatError, "decode failed")
        self.assertFalse(self.service.has_audio)
        self.assertAlmostEqual(self.service.duration, 0.0)

    def test_end_of_media_stops(self):
        self.service.play()
        self.player.mediaStatusChanged.emit(QMediaPlayer.EndOfMedia)
        self.assertFalse(self.service.is_playing)
        self.assertAlmostEqual(self.service.position, 10.0)


if __name__ == "__main__":
    unittest.main()
