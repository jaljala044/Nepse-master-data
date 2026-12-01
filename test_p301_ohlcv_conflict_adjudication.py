import json
import unittest
from pathlib import Path

from tools.p301_ohlcv_conflict_adjudication import (
    field_verdict, gap_disposition, norm_field, validate,
)

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"


class TestP301Evidence(unittest.TestCase):
    def test_validate_committed_evidence(self):
        r = validate()
        self.assertEqual(r["gap_rows"], 1352)
        self.assertEqual(r["admitted_records"], 0)

    def test_disposition_partition(self):
        d = json.loads((EV / "p301_ohlcv_conflict_adjudication_2026-12-01.json").read_text())
        t = d["totals"]["by_disposition"]
        self.assertEqual(sum(t.values()), 1352)
        self.assertGreater(t.get("CHRONOLOGY_UNRESOLVED", 0), 1000)
        self.assertGreater(t.get("INDEPENDENT_SECONDARY_CONSENSUS", 0), 0)
        self.assertEqual(t.get("INTERNALLY_RECONCILED", 0), 0)  # no gap fully internally reconciled

    def test_chronology_holds_open_close(self):
        d = json.loads((EV / "p301_ohlcv_conflict_adjudication_2026-12-01.json").read_text())
        for r in d["results"]:
            if "open" in r["fields"] or "close" in r["fields"]:
                if r["conflict_class"] != "close_semantics_difference":
                    self.assertEqual(r["p269_disposition"], "CHRONOLOGY_UNRESOLVED")

    def test_consensus_gaps_have_consensus_verdicts(self):
        d = json.loads((EV / "p301_ohlcv_conflict_adjudication_2026-12-01.json").read_text())
        for r in d["results"]:
            if r["p269_disposition"] == "INDEPENDENT_SECONDARY_CONSENSUS":
                self.assertTrue(all(v["verdict"].startswith("SECONDARY_CONSENSUS")
                                    for v in r["field_verdicts"]))

    def test_zero_admission(self):
        for f in ["p301_ohlcv_conflict_adjudication_2026-12-01.json",
                  "p301_amount_rounding_decision_package_2026-12-01.json",
                  "p301_duplicate_contract_impact_2026-12-01.json"]:
            d = json.loads((EV / f).read_text())
            self.assertEqual(d["admitted_records"], 0)
            self.assertFalse(d["production_activation"])

    def test_packages(self):
        rp = json.loads((EV / "p301_amount_rounding_decision_package_2026-12-01.json").read_text())
        self.assertEqual(rp["rows"], 204)
        self.assertTrue(rp["decision"].startswith("KEEP_QUARANTINED"))
        dp = json.loads((EV / "p301_duplicate_contract_impact_2026-12-01.json").read_text())
        self.assertEqual(dp["duplicate_contracts"], 173)
        self.assertTrue(dp["decision"].startswith("PRESERVE_ALL_ROWS"))


class TestP301Helpers(unittest.TestCase):
    def test_norm_field(self):
        self.assertEqual(norm_field("first_rate"), "open")
        self.assertEqual(norm_field("last_rate"), "close")
        self.assertEqual(norm_field("volume"), "volume")

    def test_field_verdict_chronology(self):
        v, det = field_verdict("open", {"first_rate": "1"}, {"open": "2"}, {"open": "3"})
        self.assertEqual(v, "CHRONOLOGY_UNRESOLVED")

    def test_field_verdict_consensus(self):
        recon = {"high": "100", "low": "90", "volume": "5", "turnover": "0",
                 "first_rate": "1", "last_rate": "1"}
        ctrl = {"high": "100", "low": "90", "volume": "5", "open": "1", "close": "1"}
        sr = {"high": "100", "low": "90", "volume": "5", "open": "1", "close": "1"}
        v, _ = field_verdict("high", recon, ctrl, sr)
        self.assertEqual(v, "INTERNALLY_RECONCILED")
        ctrl2 = dict(ctrl, high="101")
        v2, _ = field_verdict("high", recon, ctrl2, sr)
        self.assertEqual(v2, "SECONDARY_CONSENSUS_FLOORSHEET_SRIJAN")

    def test_gap_disposition(self):
        g = {"conflict_class": "price_mismatch"}
        self.assertEqual(gap_disposition(g, [("CHRONOLOGY_UNRESOLVED", "")]),
                         "CHRONOLOGY_UNRESOLVED")
        self.assertEqual(gap_disposition({"conflict_class": "close_semantics_difference"},
                                          [("CHRONOLOGY_UNRESOLVED", "")]),
                         "EXTERNAL_EVIDENCE_UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
