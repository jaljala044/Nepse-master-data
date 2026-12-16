import unittest
from pathlib import Path

from tools.p301_validate_full_session_disposition import ROOT, validate


class P301FullSessionDispositionTests(unittest.TestCase):
    def test_full_expected_session_denominator_and_missing_split(self):
        result = validate(ROOT)
        self.assertEqual(result["expected_open_sessions"], 3576)
        self.assertEqual(result["expected_recon_output_dates"], 2635)
        self.assertEqual(result["missing_recon_output_dates"], 941)

    def test_floorsheet_and_daily_only_missing_counts(self):
        result = validate(ROOT)
        self.assertEqual(result["missing_with_floorsheet_path"], 172)
        self.assertEqual(result["missing_daily_bars_only"], 769)

    def test_nine_extra_dates_are_separate(self):
        result = validate(ROOT)
        self.assertEqual(result["extra_recon_dates"], 9)

    def test_all_p296_outputs_are_git_blob_pinned(self):
        result = validate(ROOT)
        self.assertEqual(result["p296_output_files"], 2644)

    def test_no_canonical_admission(self):
        result = validate(ROOT)
        self.assertEqual(result["admitted_records"], 0)
        self.assertEqual(result["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
