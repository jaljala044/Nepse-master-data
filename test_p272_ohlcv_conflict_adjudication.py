"""P272 regression tests — OHLCV conflict adjudication ledger."""
import csv
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import p272_ohlcv_conflict_adjudication as m  # noqa: E402

CSV = ROOT / "evidence" / "p272_ohlcv_conflict_adjudication_2026-12-01.csv"
JSN = ROOT / "evidence" / "p272_ohlcv_conflict_adjudication_2026-12-01.json"


class TestLedgerIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(csv.DictReader(CSV.open(newline="")))
        cls.summary = json.loads(JSN.read_text())["summary"]

    def test_exactly_1352_rows(self):
        self.assertEqual(len(self.rows), 1352)

    def test_unique_gap_ids(self):
        ids = [r["gap_id"] for r in self.rows]
        self.assertEqual(len(set(ids)), 1352)
        self.assertTrue(all(i.startswith("P266-OHV-") for i in ids))

    def test_dispositions_documented_and_sum(self):
        counts = {}
        for r in self.rows:
            self.assertIn(r["disposition"], m.DISPOSITIONS)
            counts[r["disposition"]] = counts.get(
                r["disposition"], 0) + 1
        self.assertEqual(sum(counts.values()), 1352)
        self.assertEqual(
            counts, self.summary["totals"]["by_disposition"])

    def test_every_row_has_reason_and_evidence(self):
        for r in self.rows:
            self.assertTrue(r["reason"], r["gap_id"])
            for k in ("p240_evidence", "p226_evidence",
                      "recon_evidence", "control_evidence"):
                self.assertTrue(r[k], (r["gap_id"], k))
            self.assertEqual(r["admitted_records"], "0")

    def test_field_verdicts_parse_and_cover_fields(self):
        for r in self.rows:
            fv = json.loads(r["field_verdicts"])
            self.assertTrue(fv, r["gap_id"])
            self.assertEqual({v["field"] for v in fv},
                             set(r["fields"].split("|")))
            for v in fv:
                self.assertIn(v["verdict"],
                              {"AGREES_ON_RECOMPUTE", "DIFFERS",
                               "MISSING_RECON", "MISSING_CONTROL",
                               "BOTH_MISSING", "INVALID_NUMERIC_EVIDENCE"})

    def test_class_disposition_consistency(self):
        # class-based dispositions must match register class
        for r in self.rows:
            if r["conflict_class"] == "close_semantics_difference":
                self.assertEqual(r["disposition"],
                                 "CLOSE_SEMANTICS_UNRESOLVED")
            elif r["conflict_class"] == "volume_mismatch":
                self.assertEqual(r["disposition"],
                                 "VOLUME_OR_TURNOVER_CONFLICT")

    def test_no_winner_selected(self):
        # ledger must not contain adjudicated/winning values
        for r in self.rows:
            self.assertNotIn("winner", r["disposition"].lower())
            self.assertNotIn("selected", r["disposition"].lower())
        self.assertFalse(self.summary["production_activation"])
        self.assertEqual(self.summary["admitted_records"], 0)


class TestHelpers(unittest.TestCase):
    def test_num_decimal_normalization(self):
        self.assertEqual(m._num("365.0"), m._num("365"))
        self.assertIsNone(m._num(""))
        self.assertIsNone(m._num("abc"))

    def test_eq(self):
        self.assertTrue(m._eq("365.0", "365"))
        self.assertFalse(m._eq("365", "362"))
        self.assertFalse(m._eq("", "365"))

    def test_field_verdicts_missing_both(self):
        fv = m._field_verdicts(["open"], None, None, None)
        self.assertEqual(fv[0]["verdict"], "BOTH_MISSING")

    def test_invalid_numeric_is_not_reported_as_a_source_difference(self):
        verdicts = m._field_verdicts(
            ["high"], {"high": "N/A"}, {"high": "10"}, None)
        self.assertEqual(verdicts[0]["recon_value"], "N/A")
        self.assertEqual(verdicts[0]["control_value"], "10")
        self.assertEqual(verdicts[0]["verdict"], "INVALID_NUMERIC_EVIDENCE")
        status, _ = m._disposition(
            ("ABC", "2016-01-01"), {}, {"class": "price_mismatch"},
            ["high"], {"high": "N/A"}, {"high": "10"}, None,
            set(), set(), {"ABC": {"security_id": "1"}}, verdicts, "NOT_READY")
        self.assertEqual(status, "UNRESOLVED_INSUFFICIENT_EVIDENCE")

    def test_disposition_missing_source(self):
        d, _ = m._disposition(("X", "2015-01-01"), {}, None, ["open"],
                              None, {"source_id": "chukul"}, None,
                              set(), set(), {}, [], "NOT_READY")
        self.assertEqual(d, "DUPLICATE_OR_MISSING_SOURCE_RECORD")

    def test_disposition_same_lineage(self):
        recon = {"lineage": "chukul_historydata", "source": "x"}
        ctrl = {"source_id": "chukul_historydata"}
        d, _ = m._disposition(("X", "2015-01-01"), {},
                              {"class": "price_mismatch"}, ["open"],
                              recon, ctrl, None, set(), set(),
                              {"X": {"security_id": "1"}},
                              [{"field": "open", "verdict": "DIFFERS"}],
                              "NOT_READY")
        self.assertEqual(d, "SOURCE_LINEAGE_NOT_INDEPENDENT")


if __name__ == "__main__":
    unittest.main()
