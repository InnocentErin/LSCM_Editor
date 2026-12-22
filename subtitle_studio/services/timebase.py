"""Piecewise Cytus II Tempo/Tick conversion.

Tempo values are microseconds per beat. Each tempo remains active until the
next tempo's tick, so conversion integrates segments instead of assuming BPM 0.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

from ..formats.common import FormatError
from ..models.chart import Tempo


@dataclass(frozen=True)
class _Segment:
    tick: int
    seconds: float
    tempo: int


class TempoMap:
    def __init__(self, time_base: int, tempos: list[Tempo]):
        if time_base <= 0:
            raise FormatError("谱面 time_base 必须为正整数")
        if not tempos or tempos[0].tick != 0:
            raise FormatError("谱面必须包含从 Tick 0 开始的速度")
        ordered = sorted(tempos, key=lambda tempo: tempo.tick)
        if any(tempo.value <= 0 for tempo in ordered):
            raise FormatError("Tempo 必须为正数（微秒/拍）")
        if len({tempo.tick for tempo in ordered}) != len(ordered):
            raise FormatError("tempo_list 中存在重复 Tick")
        self.time_base = time_base
        self._segments: list[_Segment] = []
        seconds = 0.0
        for index, tempo in enumerate(ordered):
            if index:
                previous = ordered[index - 1]
                seconds += (tempo.tick - previous.tick) / time_base * previous.value / 1_000_000
            self._segments.append(_Segment(tempo.tick, seconds, tempo.value))

    def to_seconds(self, tick: int) -> float:
        segment = self._segments[0]
        for candidate in self._segments[1:]:
            if candidate.tick > tick:
                break
            segment = candidate
        return segment.seconds + (tick - segment.tick) / self.time_base * segment.tempo / 1_000_000

    def to_tick(self, seconds: float) -> int:
        if seconds < 0:
            raise FormatError("谱面事件时间不能为负数")
        segment = self._segments[-1]
        for candidate in self._segments:
            if candidate.seconds > seconds:
                break
            segment = candidate
        exact = segment.tick + (seconds - segment.seconds) * 1_000_000 / segment.tempo * self.time_base
        return max(segment.tick, math.floor(exact + 0.5))
