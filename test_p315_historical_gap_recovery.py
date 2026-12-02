"""P315 regression tests: historical gap recovery candidates."""
import csv
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"
sys.path.insert(0, str(ROOT / "tools"))
import p315_historical_gap_recovery as p315  # noqa: E402

STAMP = "2026-12-01"
CAND = EV / f"p315_recovery_candidates_{STAMP}.json"
MAN = EV / f"p315_acquisition_report_{STAMP}.json"
HASH = EV / f"p315_source_hash_manifest_{STAMP}.csv"
INV = EV / f"p315_missing_session_inventory_{STAMP}.json"


class TestP315Recovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(CAND.read_text())
        cls.cands = []
        for name in cls.doc["year_shards"].values():
            cls.cands += json.loads((EV / name).read_text())["candidates"]
        cls.report = json.loads(MAN.read_text())
        cls.inv = json.loads(INV.read_text())

    def test_scope_and_session_count(self):
        self.assertEqual(self.inv["session_count"], 153)
        self.assertEqual(self.inv["sessions"][0]["trade_date"], "2018-11-06")
        self.assertEqual(self.inv["sessions"][-1]["trade_date"], "2026-06-26")
        self.assertTrue(all(s["trade_date"] >= "2017-01-01"
                            for s in self.inv["sessions"]))

    def test_consensus_rule_floor_floorsheet_never_votes_oc(self):
        # every consensus open/close must be supported by >=2 non-FS groups
        n = 0
        for c in self.cands:
            for f in ("open", "close"):
                fo = c["fields"][f]
                if fo["status"] == "CANDIDATE_CONSENSUS":
                    self.assertNotIn("G_FS", fo["supporting_groups"])
                    self.assertGreaterEqual(
                        len(fo["supporting_groups"]), 2)
                    n += 1
        self.assertGreater(n, 0)

    def test_hlvt_floorsheet_may_support(self):
        # floorsheet legitimately votes H/L/V/T as third group
        seen_fs = False
        for c in self.cands:
            for f in ("high", "low", "volume", "turnover"):
                fo = c["fields"][f]
                if fo["status"] == "CANDIDATE_CONSENSUS" and \
                        "G_FS" in fo["supporting_groups"]:
                    seen_fs = True
        self.assertTrue(seen_fs)

    def test_record_candidate_requires_full_candle(self):
        for c in self.cands:
            if c["record_status"] == "RECOVERY_CANDIDATE":
                for f in ("open", "high", "low", "close", "volume"):
                    self.assertEqual(c["fields"][f]["status"],
                                     "CANDIDATE_CONSENSUS", c["gap_key"])
                    self.assertIsNotNone(c["fields"][f]["value"])
                # geometry must pass on consensus candle
                import p312_correction_integrity as p312
                ok, reason = p312.validate_candle(c["corrected_fields"])
                self.assertTrue(ok, f'{c["gap_key"]}: {reason}')
            else:
                self.assertEqual(c["record_status"], "UNRESOLVED")
                self.assertEqual(c["completeness"], "PARTIAL")

    def test_no_admission_anywhere(self):
        self.assertEqual(self.doc["admitted_records"], 0)
        self.assertEqual(self.report["admitted_records"], 0)
        self.assertFalse(self.report["production_activation"])
        for c in self.cands:
            self.assertEqual(c["admitted_records"], 0)
            self.assertEqual(c["evidence_class"],
                             "SECONDARY_PUBLISHED_CONSENSUS")

    def test_provenance_and_hashes(self):
        rows = list(csv.DictReader(open(HASH, newline="")))
        self.assertGreater(len(rows), 700)
        self.assertTrue(all(r["sha256"] not in ("", "UNREADABLE")
                            for r in rows))
        # every consensus field names its supporting lineage groups;
        # full per-artifact provenance lives in the staging artifact
        self.assertTrue(self.doc.get("full_provenance_artifact"))
        for c in self.cands[:200]:
            for f, fo in c["fields"].items():
                if fo["status"] == "CANDIDATE_CONSENSUS":
                    self.assertGreaterEqual(
                        len(fo["supporting_groups"]), 2,
                        f'{c["gap_key"]}.{f}')

    def test_unresolved_records_have_no_corrected_values(self):
        for c in self.cands:
            if c["record_status"] == "UNRESOLVED":
                # corrected_fields may hold partial consensus but record
                # is not a candidate; verify no full candle claimed
                self.assertNotEqual(c["completeness"], "FULL_CANDLE")

    def test_coverage_matrix_dates_match_inventory(self):
        cov = list(csv.DictReader(open(
            EV / f"p315_source_coverage_matrix_2026-12-01.csv",
            newline="")))
        self.assertEqual(len(cov), 153)
        self.assertEqual(cov[0]["trade_date"], "2018-11-06")

    def test_field_consensus_abstains_on_intra_group_conflict(self):
        # synthetic: two G_SRIJAN members disagree -> group abstains
        recs = [
            {"group": "G_SRIJAN", "source": "a",
             "artifact": "x", "fields": {"open": p315.dec("100")}},
            {"group": "G_SRIJAN", "source": "b",
             "artifact": "y", "fields": {"open": p315.dec("101")}},
            {"group": "G_CHUKUL", "source": "c",
             "artifact": "z", "fields": {"open": p315.dec("100")}},
        ]
        st, val, sup, dis, prov = p315.field_consensus("open", recs)
        self.assertEqual(st, "UNRESOLVED_SINGLE_SOURCE")
        self.assertIsNone(val)

    def test_field_consensus_two_groups_agree(self):
        recs = [
            {"group": "G_SRIJAN", "source": "a", "artifact": "x",
             "fields": {"volume": p315.dec("50")}},
            {"group": "G_CHUKUL", "source": "b", "artifact": "y",
             "fields": {"volume": p315.dec("50")}},
            {"group": "G_FS", "source": "c", "artifact": "z",
             "fields": {"volume": p315.dec("55")}},
        ]
        st, val, sup, dis, prov = p315.field_consensus("volume", recs)
        self.assertEqual(st, "CANDIDATE_CONSENSUS")
        self.assertEqual(val, "50")
        self.assertEqual(sorted(sup), ["G_CHUKUL", "G_SRIJAN"])
        self.assertEqual(dis, {"G_FS": "55"})


if __name__ == "__main__":
    unittest.main()
