import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tools.historical_gap_audit import recovery_preflight as preflight

class RecoveryPreflightTests(unittest.TestCase):
    def test_hash_and_parse_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/"a.csv").write_bytes(b"symbol,turnover\nAAA,100\n")
            with patch.object(preflight,"INPUTS",("a.csv",)):
                report=preflight.inspect(root)
            self.assertTrue(report["complete"])
            self.assertEqual(report["files"][0]["rows"],1)
            self.assertFalse(report["certification_performed"])
            self.assertEqual(report["admitted_records"],0)
    def test_bad_row_and_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/"a.csv").write_text("symbol,turnover\nAAA\n")
            with patch.object(preflight,"INPUTS",("a.csv","missing.csv")):
                report=preflight.inspect(root)
            self.assertFalse(report["complete"])
            self.assertTrue(all(r["status"]=="BLOCKED_INPUT" for r in report["files"]))
    def test_outside_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            root=Path(directory)
            target=Path(outside)/"a.csv"
            target.write_text("symbol\nAAA\n")
            (root/"a.csv").symlink_to(target)
            with patch.object(preflight,"INPUTS",("a.csv",)):
                self.assertFalse(preflight.inspect(root)["complete"])
    def test_parser_selected_by_listed_name_not_target_suffix(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/"payload.csv").write_bytes(b"symbol\nAAA\n")
            (root/"a.json").symlink_to(root/"payload.csv")
            with patch.object(preflight,"INPUTS",("a.json",)):
                report=preflight.inspect(root)
            self.assertEqual(report["files"][0]["status"],"BLOCKED_INPUT")
            self.assertFalse(report["complete"])
