from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
import tempfile
import unittest

from subtitle_studio.formats.ass import (
    ass_alignment, ass_items, parse_ass, parse_ass_color, parse_ass_text, parse_ass_time,
)
from subtitle_studio.formats.chart import chart_to_dict, items_to_chart
from subtitle_studio.formats.storyboard import items_to_storyboard, storyboard_to_dict
from subtitle_studio.models.ass import AssDocument, AssEvent, AssStyle
from subtitle_studio.services.validation import chart_conflicts, validate_items

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "example" / "？！HYP3R☆0V3RD053の走馬灯！？【78Records】.ass"


@contextmanager
def ass_file(content: str):
    fd, path = tempfile.mkstemp(suffix=".ass", text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        yield Path(path)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


SAMPLE = """[Script Info]
; generated for testing
Title: 测试字幕
PlayResX: 1920
PlayResY: 1080

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: BottomCenter,微软雅黑,72,&H00FFFFFF,&H00FFFFFF,&H99000000,&H99000000,0,0,0,0,100,100,0,0,3,1,0,2,32,32,32,0
Style: TopRed,微软雅黑,60,&H000000FF,&H00FFFFFF,&H99000000,&H99000000,-1,0,0,0,100,100,0,0,3,1,0,8,32,32,32,0

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:01.29,0:00:05.27,BottomCenter,,0,0,0,,我们遇到什么困难 也不要怕
Comment: 0,0:00:02.00,0:00:03.00,BottomCenter,,0,0,0,,这条是注释
Dialogue: 0,0:00:05.42,0:00:07.26,TopRed,,0,0,0,,微笑着面对它
"""


class AssPrimitiveTests(unittest.TestCase):
    def test_color_normalisation(self):
        self.assertEqual(parse_ass_color("&H00FFFFFF"), "#FFFFFF")
        self.assertEqual(parse_ass_color("&H99000000"), "#000000")
        self.assertEqual(parse_ass_color("&H0000FF"), "#FF0000")
        self.assertEqual(parse_ass_color(""), "#FFFFFF")
        with self.assertRaises(ValueError):
            parse_ass_color("not-a-color")

    def test_time_parsing(self):
        self.assertAlmostEqual(parse_ass_time("0:00:01.29"), 1.29)
        self.assertAlmostEqual(parse_ass_time("1:02:03.40"), 3723.4)

    def test_alignment_mapping(self):
        self.assertEqual(ass_alignment(2), "lowerCenter")
        self.assertEqual(ass_alignment(5), "middleCenter")
        self.assertEqual(ass_alignment(8), "upperCenter")
        self.assertEqual(ass_alignment(99), "middleCenter")


class AssParseTests(unittest.TestCase):
    def test_sections_styles_and_events(self):
        with ass_file(SAMPLE) as path:
            document = parse_ass(path)
        self.assertEqual(document.info["title"], "测试字幕")
        self.assertEqual(document.info["playresx"], "1920")
        self.assertEqual(set(document.styles), {"BottomCenter", "TopRed"})
        self.assertEqual(document.styles["BottomCenter"].fontsize, 72)
        self.assertEqual(document.styles["BottomCenter"].primary_color, "#FFFFFF")
        self.assertEqual(document.styles["BottomCenter"].alignment, 2)
        self.assertFalse(document.styles["BottomCenter"].bold)
        self.assertTrue(document.styles["TopRed"].bold)
        self.assertEqual(document.styles["TopRed"].primary_color, "#FF0000")
        self.assertEqual(document.styles["TopRed"].alignment, 8)
        self.assertEqual(len(document.events), 3)
        dialogue = [event for event in document.events if not event.is_comment]
        comment = [event for event in document.events if event.is_comment]
        self.assertEqual(len(dialogue), 2)
        self.assertEqual(len(comment), 1)
        self.assertEqual(dialogue[0].text, "我们遇到什么困难 也不要怕")
        self.assertAlmostEqual(dialogue[0].start, 1.29)
        self.assertAlmostEqual(dialogue[0].end, 5.27)
        self.assertEqual(dialogue[1].style_name, "TopRed")

    def test_items_mapping(self):
        with ass_file(SAMPLE) as path:
            items = ass_items(parse_ass(path))
        self.assertEqual(len(items), 2)
        first = items[0]
        self.assertEqual(first.text, "我们遇到什么困难 也不要怕")
        self.assertEqual(first.color, "#FFFFFF")
        self.assertEqual(first.size, 72)
        self.assertEqual(first.align, "lowerCenter")
        self.assertEqual(first.font_weight, "regular")
        self.assertAlmostEqual(first.start, 1.29)
        self.assertAlmostEqual(first.end, 5.27)
        self.assertEqual(first.extra["ass_style"], "BottomCenter")
        second = items[1]
        self.assertEqual(second.font_weight, "bold")
        self.assertEqual(second.align, "upperCenter")

    def test_inline_overrides(self):
        style = AssStyle(name="Default", bold=False, italic=False)
        rich = parse_ass_text(r"{\b1\i1\c&H00FF00&}加粗绿{\b0\i0}普通", style)
        self.assertEqual(rich.plain_text, "加粗绿普通")
        self.assertEqual(len(rich.runs), 2)
        self.assertEqual(rich.runs[0].bold, True)
        self.assertEqual(rich.runs[0].italic, True)
        self.assertEqual(rich.runs[0].color, "#00FF00")
        self.assertFalse(rich.runs[1].bold)
        self.assertEqual(parse_ass_text(r"第一行\N第二行", style).plain_text, "第一行\n第二行")


class AssExampleTests(unittest.TestCase):
    def test_real_sample(self):
        document = parse_ass(EXAMPLE)
        items = ass_items(document)
        self.assertEqual(len(items), 97)
        self.assertEqual(items[0].text, "我们遇到什么困难 也不要怕")
        self.assertAlmostEqual(items[0].start, 1.29)
        self.assertAlmostEqual(items[0].end, 5.27)
        self.assertEqual(items[0].color, "#FFFFFF")
        self.assertEqual(items[0].size, 72)
        self.assertEqual(items[0].align, "lowerCenter")
        # 最后一条是中文结尾的省略号歌词
        self.assertIn("妈妈的影子", items[-1].text)

    def test_roundtrip_to_storyboard_and_chart(self):
        items = ass_items(parse_ass(EXAMPLE))
        # 示例文件既无违禁字符，也无时间重叠，可直接转换为两种目标格式。
        self.assertEqual(validate_items(items, "storyboard"), [])
        self.assertEqual(validate_items(items, "chart"), [])
        self.assertEqual(chart_conflicts(items), [])
        storyboard = storyboard_to_dict(items_to_storyboard(items))
        self.assertEqual(len(storyboard["texts"]), 97)
        first_text = storyboard["texts"][0]
        self.assertAlmostEqual(first_text["time"], 1.29)
        self.assertEqual(first_text["text"], "我们遇到什么困难 也不要怕")
        self.assertEqual(first_text["color"], "#FFFFFF")
        self.assertEqual(first_text["size"], 72)
        chart = chart_to_dict(items_to_chart(items))
        self.assertEqual(len(chart["event_order_list"]), 97)
        self.assertIn("我们遇到什么困难 也不要怕,#FFFFFF", chart["event_order_list"][0]["event_list"][0]["args"])


if __name__ == "__main__":
    unittest.main()
