"""Reusable Qt Multimedia session with screen-rate playback snapshots."""
from __future__ import annotations

import math

from PySide6.QtCore import QElapsedTimer, QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer


class AudioPlaybackService(QObject):
    """Own media resources and expose UI-independent playback intentions.

    ``positionFrame`` is the single snapshot consumed by the time label,
    timeline and table highlighter.  Native media positions are interpolated
    with a monotonic clock so the signal can run at the screen refresh rate.
    """

    positionFrame = Signal(float, float)
    loadedChanged = Signal(bool)
    playingChanged = Signal(bool)
    sourceChanged = Signal(str)
    errorOccurred = Signal(str)

    def __init__(self, parent: QObject | None = None, *, player=None, output=None):
        super().__init__(parent)
        self._player = player or QMediaPlayer(self)
        self._output = output or QAudioOutput(self)
        self._player.setAudioOutput(self._output)

        self._loaded = False
        self._playing = False
        self._source = ""
        self._position = 0.0
        self._duration = 0.0
        self._play_start = 0.0
        self._anchor_position = 0.0
        self._clock = QElapsedTimer()
        self._clock.start()

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self._publish_frame)
        self.set_refresh_rate(60.0)

        self._player.durationChanged.connect(self._on_duration_changed)
        self._player.positionChanged.connect(self._on_native_position)
        self._player.playbackStateChanged.connect(self._on_playback_state)
        self._player.errorOccurred.connect(self._on_error)
        media_status = getattr(self._player, "mediaStatusChanged", None)
        if media_status is not None:
            media_status.connect(self._on_media_status)

    @property
    def has_audio(self) -> bool:
        return self._loaded

    @property
    def is_playing(self) -> bool:
        return self._playing

    @property
    def source(self) -> str:
        return self._source

    @property
    def duration(self) -> float:
        return self._duration

    @property
    def position(self) -> float:
        return self._current_position()

    @property
    def play_start(self) -> float:
        return self._play_start

    @property
    def refresh_interval_ms(self) -> int:
        return self._timer.interval()

    def set_refresh_rate(self, refresh_rate: float) -> None:
        """Configure the frame timer from the active screen, with a safe fallback."""
        if not math.isfinite(refresh_rate) or refresh_rate <= 0:
            refresh_rate = 60.0
        self._timer.setInterval(max(1, round(1000.0 / refresh_rate)))

    def load(self, path: str) -> None:
        if not path:
            return
        self.stop()
        self._duration = 0.0
        self._source = path
        self._loaded = True
        self._player.setSource(QUrl.fromLocalFile(path))
        self.sourceChanged.emit(path)
        self.loadedChanged.emit(True)
        self._publish_frame()

    def play(self) -> None:
        if not self._loaded:
            return
        if self._duration > 0 and self._current_position() >= self._duration - 0.0005:
            self.seek(0.0)
        self._play_start = self._position
        self._anchor_position = self._position
        self._clock.restart()
        self._set_playing(True)
        self._player.play()
        self._publish_frame()

    def pause(self) -> None:
        """Pause in place, retaining the current position for the next play."""
        self._sync_to_clock()
        self._player.pause()
        self._set_playing(False)
        self._publish_frame()

    def pause_and_return(self) -> None:
        """Pause and return to where the current play/replay action began."""
        target = self._play_start
        self.pause()
        self.seek(target)

    def stop(self) -> None:
        self.pause()
        self._play_start = 0.0
        self._set_position(0.0, update_player=True)
        self._publish_frame()

    def replay(self) -> None:
        if not self._loaded:
            return
        self.seek(0.0)
        self.play()

    def toggle_pause_return(self) -> None:
        if self._playing:
            self.pause_and_return()
        else:
            self.play()

    def seek(self, seconds: float) -> None:
        if not self._loaded or not math.isfinite(seconds):
            return
        self._set_position(seconds, update_player=True)
        self._play_start = self._position
        self._publish_frame()

    def shutdown(self) -> None:
        self._set_playing(False)
        self._player.stop()
        self._timer.stop()

    def _set_position(self, seconds: float, *, update_player: bool) -> None:
        position = max(0.0, seconds)
        if self._duration > 0:
            position = min(position, self._duration)
        self._position = position
        self._anchor_position = position
        self._clock.restart()
        if update_player:
            self._player.setPosition(round(position * 1000.0))

    def _current_position(self) -> float:
        position = self._anchor_position
        if self._playing:
            position += self._clock.elapsed() / 1000.0
        if self._duration > 0:
            position = min(position, self._duration)
        return max(0.0, position)

    def _sync_to_clock(self) -> None:
        self._position = self._current_position()
        self._anchor_position = self._position
        if self._playing:
            self._clock.restart()

    def _publish_frame(self) -> None:
        self._position = self._current_position()
        self.positionFrame.emit(self._position, self._duration)

    def _set_playing(self, playing: bool) -> None:
        changed = self._playing != playing
        self._playing = playing
        if playing:
            self._timer.start()
        else:
            self._timer.stop()
        if changed:
            self.playingChanged.emit(playing)

    def _on_duration_changed(self, milliseconds: int) -> None:
        self._duration = max(0.0, milliseconds / 1000.0)
        if self._position > self._duration:
            self._set_position(self._duration, update_player=False)
        self._publish_frame()

    def _on_native_position(self, milliseconds: int) -> None:
        position = max(0.0, milliseconds / 1000.0)
        if self._duration > 0:
            position = min(position, self._duration)
        self._position = position
        self._anchor_position = position
        if self._playing:
            self._clock.restart()
        self._publish_frame()

    def _on_playback_state(self, state) -> None:
        playing = state == QMediaPlayer.PlayingState
        if playing:
            self._anchor_position = self._position
            self._clock.restart()
        self._set_playing(playing)
        self._publish_frame()

    def _on_media_status(self, status) -> None:
        if status == QMediaPlayer.EndOfMedia:
            self._set_position(self._duration, update_player=False)
            self._set_playing(False)
            self._publish_frame()

    def _on_error(self, _error, error_string: str) -> None:
        self._set_playing(False)
        self._loaded = False
        self._duration = 0.0
        self._set_position(0.0, update_player=False)
        self.loadedChanged.emit(False)
        self._publish_frame()
        detail = error_string.strip() or self._player.errorString() or "无法解码或播放该音频文件。"
        self.errorOccurred.emit(detail)
