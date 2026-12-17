#!/usr/bin/env python3
import csv
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "tools"))
from a8_overlay_contract import load_verified_overlay


class OverlayCompletionManifestTests(unittest.TestCase):
    def make_fixture(self, root: Path):
        overlay = root / "overlay.csv"
        overlay.write_text("symbol,trade_date,turnover_status\nAAA,2026-01-01,MISSING\n",
                           encoding="utf-8")
        summary = root / "summary.json"
        summary.write_text('{"admitted_records":0}\n', encoding="utf-8")
        manifest = {
            "kind": "a3_turnover_evidence_propagation_completion",
            "complete": True,
            "overlay_path": str(overlay),
            "overlay_sha256": hashlib.sha256(overlay.read_bytes()).hexdigest(),
            "summary_path": str(summary),
            "summary_sha256": hashlib.sha256(summary.read_bytes()).hexdigest(),
            "admitted_records": 0,
            "production_eligible": False,
        }
        manifest_path = Path(str(overlay) + ".manifest.json")
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        return overlay, summary, manifest_path, manifest

    def test_valid_manifest_returns_bound_rows_and_hashes(self):
        with tempfile.TemporaryDirectory() as td:
            overlay, _, _, _ = self.make_fixture(Path(td))
            rows, binding = load_verified_overlay(overlay)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["symbol"], "AAA")
            self.assertEqual(binding["overlay_sha256"],
                             hashlib.sha256(overlay.read_bytes()).hexdigest())
            self.assertFalse(binding["production_eligible"])

    def test_missing_manifest_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            overlay = Path(td) / "overlay.csv"
            overlay.write_text("symbol\nAAA\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "manifest_missing"):
                load_verified_overlay(overlay)

    def test_overlay_tampering_fails(self):
        with tempfile.TemporaryDirectory() as td:
            overlay, _, _, _ = self.make_fixture(Path(td))
            overlay.write_text(overlay.read_text() + "BBB,2026-01-02,MISSING\n")
            with self.assertRaisesRegex(ValueError, "sha256_mismatch"):
                load_verified_overlay(overlay)

    def test_wrong_manifest_path_fails(self):
        with tempfile.TemporaryDirectory() as td:
            overlay, _, manifest_path, manifest = self.make_fixture(Path(td))
            manifest["overlay_path"] = str(Path(td) / "other.csv")
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "path_mismatch"):
                load_verified_overlay(overlay)

    def test_wrong_manifest_kind_fails(self):
        with tempfile.TemporaryDirectory() as td:
            overlay, _, manifest_path, manifest = self.make_fixture(Path(td))
            manifest["kind"] = "untrusted_other_manifest"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "manifest_kind_invalid"):
                load_verified_overlay(overlay)

    def test_nonzero_admission_fails(self):
        with tempfile.TemporaryDirectory() as td:
            overlay, _, manifest_path, manifest = self.make_fixture(Path(td))
            manifest["admitted_records"] = 1
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "admission_must_remain_zero"):
                load_verified_overlay(overlay)

    def test_summary_tampering_fails(self):
        with tempfile.TemporaryDirectory() as td:
            overlay, summary, _, _ = self.make_fixture(Path(td))
            summary.write_text('{"admitted_records":1}\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "summary_sha256_mismatch"):
                load_verified_overlay(overlay)


if __name__ == "__main__":
    unittest.main()
