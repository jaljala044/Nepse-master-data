#!/usr/bin/env python3
"""Regression tests for agent10_ca_clearance_manifest_v2 integrity.

Verifies every bound file's SHA-256 against committed bytes and that
superseded hashes are preserved (never rewritten) for the four files
whose bytes legitimately evolved after the v1 manifest.
"""
import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
MANIFEST = ROOT / "evidence" / "agent10_ca_clearance_manifest_v2_2026-12-05.json"
EXPECTED_SUPERSEDED = {
    "out_json",
    "out_csv",
    "input:p_agent4_case_verification_notes_2026-12-03.json",
    "input:p_agent4_ocr_app_ca_index_2026-12-03.json",
}


class ManifestV2Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = json.loads(MANIFEST.read_text())

    def test_admitted_records_zero(self):
        self.assertEqual(self.m["admitted_records"], 0)

    def test_all_entries_hash_match(self):
        for key, entry in self.m["files"].items():
            p = ROOT / entry["path"]
            self.assertTrue(p.is_file(), f"missing {entry['path']}")
            data = p.read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(),
                             entry["sha256"], key)
            self.assertEqual(len(data), entry["bytes"], key)

    def test_superseded_set_exact(self):
        superseded = {k for k, v in self.m["files"].items()
                      if "superseded_manifest_sha256" in v}
        self.assertEqual(superseded, EXPECTED_SUPERSEDED)

    def test_superseded_hashes_preserved(self):
        for key in EXPECTED_SUPERSEDED:
            v1 = json.loads((ROOT / "evidence" /
                             "agent10_ca_clearance_manifest_2026-12-03.json")
                            .read_text())["files"][key]
            self.assertEqual(self.m["files"][key]["superseded_manifest_sha256"],
                             v1["sha256"], key)

    def test_v1_manifest_preserved(self):
        v1 = json.loads((ROOT / "evidence" /
                         "agent10_ca_clearance_manifest_2026-12-03.json")
                        .read_text())
        self.assertEqual(v1["artifact"],
                         "agent10_ca_clearance_manifest_2026-12-03")
        self.assertEqual(len(v1["files"]), 22)


if __name__ == "__main__":
    unittest.main()
