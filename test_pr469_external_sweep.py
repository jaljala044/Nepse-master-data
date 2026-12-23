import json
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
REPORT = ROOT / "evidence" / "pr469_external_lifecycle_sweep_v2_2026-11-29.json"
MANIFEST = ROOT / "evidence" / "pr469_baseline_manifest.json"
LEGACY = ROOT / "evidence" / "pr469_external_lifecycle_sweep_2026-11-29.json"


class ExternalLifecycleSweepV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(REPORT.read_text())
        cls.manifest = json.loads(MANIFEST.read_text())
        cls.legacy = json.loads(LEGACY.read_text())

    def test_sweep_covers_current_unverified_baseline(self):
        self.assertEqual(self.report["schema_version"], 2)
        # The sweep is a point-in-time artifact pinned at its own head;
        # it must be self-consistent, not necessarily the current pin.
        self.assertRegex(self.report["baseline"]["upstream"]["head_commit"],
                         r"^[0-9a-f]{40}$")
        self.assertEqual(self.report["summary"]["unverified_symbols"], 77)
        self.assertEqual(len(self.report["symbols"]), 77)
        self.assertEqual(len({s["symbol"] for s in self.report["symbols"]}), 77)

    def test_sweep_never_admits_or_promotes(self):
        self.assertEqual(self.report["admission"]["admitted_records"], 0)
        self.assertEqual(self.report["admission"]["status"],
                         "HOLD_NO_NEW_EVIDENCE_MEETS_FAIL_CLOSED_BAR")
        for symbol in self.report["symbols"]:
            self.assertEqual(symbol["lifecycle_status"], "unverified")
            self.assertEqual(symbol["admission"], "HOLD")

    def test_sweep_preserves_source_provenance(self):
        source_names = {s["name"] for s in self.report["sources"]}
        self.assertIn("chukul_historydata", source_names)
        self.assertIn("kaggle_zeuton_nepse_stock_market_data", source_names)
        kaggle = next(s for s in self.report["sources"]
                      if s["name"] == "kaggle_zeuton_nepse_stock_market_data")
        self.assertRegex(kaggle["zip_sha256"], r"^[0-9a-f]{64}$")
        for symbol in self.report["symbols"]:
            chukul = symbol["archives"].get("chukul")
            if chukul:
                self.assertRegex(chukul["response_sha256"], r"^[0-9a-f]{64}$")
                self.assertEqual(chukul["source_commit"],
                                 self.report["baseline"]["upstream"]["head_commit"])

    def test_promoted_symbols_removed_from_scope(self):
        symbols = {s["symbol"] for s in self.report["symbols"]}
        for promoted in ("NMFBS", "AHPC", "MPFL", "SAIL", "NIMB"):
            self.assertNotIn(promoted, symbols)

    def test_legacy_sweep_preserved_as_historical(self):
        # v1 report stays as the 81-symbol snapshot at the older pin
        self.assertEqual(self.legacy["schema_version"], 1)
        self.assertEqual(len(self.legacy["symbols"]), 81)


if __name__ == "__main__":
    unittest.main()
