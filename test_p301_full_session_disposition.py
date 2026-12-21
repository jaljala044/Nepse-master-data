import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.p301_validate_full_session_disposition import (
    ROOT,
    git_blob_sha1,
    validate,
    verify_input_pins,
)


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

    def test_declared_input_blob_pins_are_verified(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            evidence = root / "evidence"
            evidence.mkdir()
            source = evidence / "calendar.csv"
            source.write_bytes(b"date\n2026-01-01\n")
            pins = {
                "calendar": {
                    "path": "evidence/calendar.csv",
                    "git_blob_sha1": git_blob_sha1(source.read_bytes()),
                }
            }
            self.assertEqual(
                verify_input_pins(root, pins),
                {"calendar": pins["calendar"]["git_blob_sha1"]},
            )

    def test_changed_pinned_input_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            evidence = root / "evidence"
            evidence.mkdir()
            source = evidence / "calendar.csv"
            source.write_bytes(b"date\n2026-01-01\n")
            pins = {
                "calendar": {
                    "path": "evidence/calendar.csv",
                    "git_blob_sha1": git_blob_sha1(source.read_bytes()),
                }
            }
            source.write_bytes(b"date\n2026-01-02\n")
            with self.assertRaisesRegex(AssertionError, "Git blob SHA-1 mismatch"):
                verify_input_pins(root, pins)

    def test_pinned_input_path_cannot_escape_repository(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaisesRegex(AssertionError, "path escapes repository root"):
                verify_input_pins(
                    root,
                    {"outside": {"path": "../outside.csv", "git_blob_sha1": "0" * 40}},
                )

    def test_validator_refuses_python_optimization_mode(self):
        script = (
            "import tools.p301_validate_full_session_disposition"
        )
        result = subprocess.run(
            [sys.executable, "-O", "-c", script],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("refuses Python -O/-OO", result.stderr)

    def test_no_canonical_admission(self):
        result = validate(ROOT)
        self.assertEqual(result["admitted_records"], 0)
        self.assertEqual(result["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
