import json
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
REPORT = ROOT / "evidence" / "pr469_external_lifecycle_sweep_2026-11-29.json"
MANIFEST = ROOT / "evidence" / "pr469_baseline_manifest.json"


class ExternalLifecycleSweepTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(REPORT.read_text())
        cls.manifest = json.loads(MANIFEST.read_text())

    def test_sweep_covers_current_unverified_baseline(self):
        self.assertEqual(self.report["schema_version"], 1)
        self.assertEqual(self.report["baseline"]["upstream"]["head_commit"], self.manifest["upstream"]["head_commit"])
        self.assertEqual(self.report["summary"]["unverified_symbols"], 81)
        self.assertEqual(len(self.report["symbols"]), 81)
        self.assertEqual(len({s["symbol"] for s in self.report["symbols"]}), 81)

    def test_sweep_never_admits_or_promotes(self):
        self.assertEqual(self.report["admission"]["admitted_records"], 0)
        self.assertEqual(self.report["admission"]["status"], "HOLD_NO_NEW_EVIDENCE_MEETS_FAIL_CLOSED_BAR")
        for symbol in self.report["symbols"]:
            self.assertEqual(symbol["lifecycle_status"], "unverified")
            self.assertEqual(symbol["admission"], "HOLD")
        for candidate in self.report["review_candidates"]:
            self.assertEqual(candidate["admission"], "HOLD_REQUIRES_UPSTREAM_REVIEW")
            self.assertEqual(candidate["session_status"], "verified_open")

    def test_sweep_preserves_source_provenance(self):
        source_names = {s["name"] for s in self.report["sources"]}
        self.assertIn("chukul_historydata", source_names)
        self.assertIn("kaggle_zeuton_nepse_stock_market_data", source_names)
        kaggle = next(s for s in self.report["sources"] if s["name"] == "kaggle_zeuton_nepse_stock_market_data")
        self.assertRegex(kaggle["zip_sha256"], r"^[0-9a-f]{64}$")
        for symbol in self.report["symbols"]:
            chukul = symbol["archives"].get("chukul")
            if chukul:
                self.assertRegex(chukul["response_sha256"], r"^[0-9a-f]{64}$")
                self.assertEqual(chukul["source_commit"], self.manifest["upstream"]["head_commit"])


if __name__ == "__main__":
    unittest.main()
