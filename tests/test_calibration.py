from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from subtitle_studio.models.common import RichText, SubtitleItem
from subtitle_studio.services.calibration import (
    GLOBAL_SCOPE, SELECTION_SCOPE, negative_time_issues, shifted_times,
    shift_times_in_place,
)
from subtitle_studio.ui.dialogs import DelayCalibrationDialog


def _items():
    return [
        SubtitleItem(uid="a", rich_text=RichText.from_plain("甲"), start=1.0, end=2.0),
        SubtitleItem(uid="b", rich_text=RichText.from_plain("乙"), start=3.0, end=5.0),
        SubtitleItem(uid="c", rich_text=RichText.from_plain("丙"), start=10.0),
    ]


class CalibrationServiceTests(unittest.TestCase):
    def test_shift_times_moves_start_and_end(self):
        items = _items()
        shift_times_in_place(items, 2.0)
        self.assertEqual([item.start for item in items], [3.0, 5.0, 12.0])
        self.assertEqual(items[0].end, 4.0)
        self.assertEqual(items[1].end, 7.0)
        self.assertIsNone(items[2].end)

    def test_shifted_times_does_not_mutate_source(self):
        items = _items()
        result = shifted_times(items, -0.5)
        self.assertEqual(result[0].start, 0.5)
        self.assertEqual(items[0].start, 1.0)
        self.assertEqual(items[0].end, 2.0)

    def test_positive_offset_has_no_issues(self):
        self.assertEqual(negative_time_issues(_items(), 1.0), [])

    def test_zero_boundary_is_not_negative(self):
        items = [SubtitleItem(uid="a", rich_text=RichText.from_plain("甲"), start=2.0, end=3.0)]
        self.assertEqual(negative_time_issues(items, -2.0), [])

    def test_negative_start_detected(self):
        issues = negative_time_issues(_items(), -2.0)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].field, "start")
        self.assertIn("起始时间", issues[0].message)

    def test_negative_start_and_end_detected(self):
        items = [SubtitleItem(uid="a", rich_text=RichText.from_plain("甲"), start=0.0, end=0.5)]
        issues = negative_time_issues(items, -1.0)
        self.assertEqual([issue.field for issue in issues], ["start", "end"])
        self.assertIn("结束时间", issues[1].message)

    def test_missing_end_only_checks_start(self):
        items = [SubtitleItem(uid="a", rich_text=RichText.from_plain("甲"), start=0.5)]
        issues = negative_time_issues(items, -1.0)
        self.assertEqual([issue.field for issue in issues], ["start"])

    def test_shift_selected_times_only_moves_named_rows(self):
        items = _items()
        shift_times_in_place(items, 2.0, [1])
        self.assertEqual([item.start for item in items], [1.0, 5.0, 10.0])
        self.assertEqual(items[1].end, 7.0)

    def test_shifted_selected_times_does_not_mutate_source(self):
        items = _items()
        result = shifted_times(items, -0.5, [0])
        self.assertEqual(result[0].start, 0.5)
        self.assertEqual(items[0].start, 1.0)

    def test_selection_only_checks_selected_rows(self):
        self.assertEqual(negative_time_issues(_items(), -2.0, [1, 2]), [])
        issues = negative_time_issues(_items(), -2.0, [0])
        self.assertEqual([issue.field for issue in issues], ["start"])

    def test_indices_ignores_out_of_range_rows(self):
        self.assertEqual(negative_time_issues(_items(), -2.0, [99, -1]), [])


class DelayCalibrationDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_defaults_to_global_mode_and_zero(self):
        dialog = DelayCalibrationDialog(lambda offset, mode: [])
        self.assertEqual(dialog.value(), 0.0)
        self.assertEqual(dialog.mode(), GLOBAL_SCOPE)
        dialog.close()

    def test_selection_disabled_without_selection(self):
        dialog = DelayCalibrationDialog(lambda offset, mode: [])
        self.assertFalse(dialog.selection_radio.isEnabled())
        dialog.close()

    def test_selection_enabled_with_selection(self):
        dialog = DelayCalibrationDialog(lambda offset, mode: [], has_selection=True)
        self.assertTrue(dialog.selection_radio.isEnabled())
        dialog.close()

    def test_selection_switch_changes_mode(self):
        dialog = DelayCalibrationDialog(lambda offset, mode: [], has_selection=True)
        dialog.selection_radio.setChecked(True)
        self.assertEqual(dialog.mode(), SELECTION_SCOPE)
        dialog.close()

    def test_default_scope_preselects_selection_mode(self):
        dialog = DelayCalibrationDialog(
            lambda offset, mode: [], has_selection=True, default_scope=SELECTION_SCOPE,
        )
        self.assertEqual(dialog.mode(), SELECTION_SCOPE)
        dialog.close()

    def test_selection_scope_falls_back_to_global_without_selection(self):
        dialog = DelayCalibrationDialog(
            lambda offset, mode: [], has_selection=False, default_scope=SELECTION_SCOPE,
        )
        self.assertEqual(dialog.mode(), GLOBAL_SCOPE)
        dialog.close()

    def test_dialog_wires_validator_for_global(self):
        dialog = DelayCalibrationDialog(lambda offset, mode: negative_time_issues(_items(), offset))
        self.assertEqual(dialog._validate(1.0, GLOBAL_SCOPE), [])
        self.assertTrue(dialog._validate(-2.0, GLOBAL_SCOPE))
        dialog.close()

    def test_dialog_wires_validator_for_selection(self):
        def validate(offset, mode):
            indices = [0] if mode == SELECTION_SCOPE else None
            return negative_time_issues(_items(), offset, indices)
        dialog = DelayCalibrationDialog(validate, has_selection=True)
        self.assertEqual(dialog._validate(-0.5, SELECTION_SCOPE), [])
        dialog.close()


if __name__ == "__main__":
    unittest.main()
