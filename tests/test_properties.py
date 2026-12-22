from __future__ import annotations

import unittest

from subtitle_studio.models.common import RichText, SubtitleItem
from subtitle_studio.services.properties import (
    PROPERTY_MARKER, apply_bundle, collect_bundle, decode_bundle, encode_bundle,
)


def _item() -> SubtitleItem:
    return SubtitleItem(
        uid="a", rich_text=RichText.from_plain("正文", "#FFFFFF").with_color(0, 1, "#FF0000"),
        x=10, y=20, size=30, start=1.5, fade_in=0.2, fade_out=0.3, end=3.0,
    )


class PropertyBundleTests(unittest.TestCase):
    def test_collect_and_apply_roundtrip(self):
        source = _item()
        target = SubtitleItem(uid="b", rich_text=RichText.from_plain("目标"), start=9.0, end=10.0)
        bundle = collect_bundle(source, ["content", "position", "size", "start", "fade_in", "fade_out", "end"])
        apply_bundle(target, bundle)
        self.assertEqual(target.text, "正文")
        self.assertEqual((target.x, target.y), (10, 20))
        self.assertEqual(target.size, 30)
        self.assertEqual(target.start, 1.5)
        self.assertEqual(target.end, 3.0)

    def test_apply_only_selected_fields(self):
        source = _item()
        target = SubtitleItem(uid="b", rich_text=RichText.from_plain("目标"), start=9.0, end=10.0)
        bundle = collect_bundle(source, ["size"])
        apply_bundle(target, bundle)
        self.assertEqual(target.size, 30)
        self.assertEqual(target.text, "目标")
        self.assertEqual(target.start, 9.0)

    def test_marker_roundtrip(self):
        bundle = collect_bundle(_item(), ["content", "position", "start"])
        decoded = decode_bundle(encode_bundle(bundle))
        self.assertIsNotNone(decoded)
        self.assertEqual(decoded.names, ["content", "position", "start"])
        self.assertEqual(decoded.fields["position"], [10, 20])

    def test_decode_plain_text_returns_none(self):
        self.assertIsNone(decode_bundle("普通文本"))
        self.assertIsNone(decode_bundle(""))
        self.assertIsNone(decode_bundle(None))

    def test_encode_includes_marker(self):
        bundle = collect_bundle(_item(), ["size"])
        self.assertTrue(encode_bundle(bundle).startswith(PROPERTY_MARKER))


if __name__ == "__main__":
    unittest.main()
