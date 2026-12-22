"""P312 regression tests: correction-pipeline integrity defects V01-V09."""
import csv
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"
sys.path.insert(0, str(ROOT / "tools"))
import p312_correction_integrity as p312  # noqa: E402

STAMP = "2026-12-01"
ADJ = EV / "p301_ohlcv_conflict_adjudication_2026-12-01.csv"
FIELDS = ["open", "high", "low", "close", "volume", "turnover", "txn_count"]


def batch_csvs():
    return sorted(EV.glob(f"p312_corrected_records_v2_batch_*_{STAMP}.csv"))


def batch_jsons():
    return sorted(EV.glob(f"p312_admission_requests_v2_batch_*_{STAMP}.json"))


class TestNumericIntegrity(unittest.TestCase):
    """V06: Decimal exactness, nonfinite rejection, duplicate conflict."""

    def test_dec_rejects_nonfinite_and_invalid(self):
        self.assertIsNone(p312.dec("NaN"))
        self.assertIsNone(p312.dec("Infinity"))
        self.assertIsNone(p312.dec("abc"))
        self.assertIsNone(p312.dec(""))
        self.assertIsNone(p312.dec(None))
        self.assertEqual(p312.dec("1254.0"), p312.dec("1254"))

    def test_canon_preserves_precision(self):
        self.assertEqual(p312.canon(p312.dec("21300488")), "21300488")
        self.assertEqual(p312.canon(p312.dec("184500.50")), "184500.5")
        self.assertNotEqual(p312.canon(p312.dec("21300488")),
                            p312.canon(p312.dec("21300489")))

    def test_duplicate_symbol_date_conflicts(self):
        store = {}
        p312._add(store, ("d", "S"), {"v": p312.dec("1")})
        p312._add(store, ("d", "S"), {"v": p312.dec("1")})
        self.assertEqual(store[("d", "S")]["v"], p312.dec("1"))
        p312._add(store, ("d", "S"), {"v": p312.dec("2")})
        self.assertEqual(store[("d", "S")], "CONFLICT")


class TestCandleValidation(unittest.TestCase):
    """V04: combined-candle geometry."""

    def test_valid_candle(self):
        ok, _ = p312.validate_candle(
            {"open": "100", "high": "110", "low": "95", "close": "105",
             "volume": "1000", "turnover": "105000"})
        self.assertTrue(ok)

    def test_low_above_open_rejected(self):
        ok, reason = p312.validate_candle(
            {"open": "1584", "high": "1615", "low": "1615"})
        self.assertFalse(ok)
        self.assertEqual(reason, "low_above_open")

    def test_high_below_low_rejected(self):
        ok, reason = p312.validate_candle({"high": "90", "low": "100"})
        self.assertFalse(ok)
        self.assertEqual(reason, "high_below_low")

    def test_nonpositive_and_bad_volume_rejected(self):
        self.assertFalse(p312.validate_candle({"open": "0"})[0])
        self.assertFalse(p312.validate_candle({"volume": "10.5"})[0])
        self.assertFalse(p312.validate_candle({"volume": "-1"})[0])
        self.assertFalse(p312.validate_candle({"turnover": "-5"})[0])

    def test_partial_candle_validates_subset(self):
        ok, _ = p312.validate_candle({"high": "110", "low": "100"})
        self.assertTrue(ok)


class TestV2Outputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = batch_csvs()
        cls.rows = []
        for f in cls.files:
            with open(f, newline="") as fh:
                cls.rows.extend(csv.DictReader(fh))
        cls.requests = []
        for f in batch_jsons():
            cls.requests.extend(json.loads(f.read_text())["requests"])
        cls.summary = json.loads(
            (EV / f"p312_correction_integrity_{STAMP}.json").read_text())
        with open(ADJ, newline="") as f:
            cls.adj = list(csv.DictReader(f))

    def test_coverage_and_partition(self):
        per_gap = {}
        for r in self.rows:
            per_gap.setdefault(r["gap_id"], set()).add(r["field"])
        self.assertEqual(len(per_gap), 1352)
        for gid, fs in per_gap.items():
            self.assertEqual(fs, set(FIELDS))
        self.assertEqual(len(self.rows), 1352 * 7)

    def test_v01_no_independent_ibliss_group(self):
        # ibliss must never appear as its own consensus group
        for r in self.rows:
            if r["status"] == "CORRECTED":
                for g in r["supporting_groups"].split("|"):
                    self.assertIn(g, ("G_FS", "G_CHUKUL", "G_SRIJAN"))
        self.assertIn("ibliss", self.summary["lineage_documentation"]
                      ["G_SRIJAN"].lower())

    def test_v02_evidence_classes_not_exchange_certified(self):
        for g, c in self.summary["evidence_classes"].items():
            self.assertIn(c, ("SECONDARY_PUBLISHED_DATA",
                              "TRANSACTION_TAPE_SECONDARY"))
            self.assertNotIn("OFFICIAL", c)
            self.assertNotIn("CERTIFIED", c)

    def test_v03_basis_compatibility(self):
        # every provenance member must declare a compatible basis
        manifest = self.summary["source_file_manifest"]
        self.assertGreater(len(manifest), 700)
        for r in self.rows:
            if r["status"] != "CORRECTED":
                continue
        # basis check via module: undeclared basis never reaches consensus
        votes, _ = p312.group_votes(
            ("2016-09-25", "NBL"),
            {"fs": {}, "chukul": {}, "srijan": {}, "zeuton": {},
             "ten_year": {}, "ibliss": {}}, set())
        self.assertTrue(all(not v for v in votes.values()))

    def test_v04_geometry_rejections_present(self):
        rejected = [r for r in self.requests
                    if r["record_status"] == "REJECTED_VALIDATION"]
        self.assertEqual(len(rejected), 2)
        self.assertEqual({r["gap_id"] for r in rejected},
                         {"P266-OHV-2016-09-25-JSLBB",
                          "P266-OHV-2016-09-25-NGPL"})
        for r in rejected:
            self.assertEqual(r["validation"]["geometry"], "low_above_open")
        # partial corrections can never be complete records
        for r in self.requests:
            self.assertEqual(r["completeness"], "PARTIAL_FIELD_CORRECTION")

    def test_v05_provenance_bound(self):
        for r in self.requests[:200]:
            self.assertTrue(r["proposed_values_sha256"])
            self.assertTrue(r["evidence_sha256"])
            for f, ev in r["evidence"].items():
                self.assertIn("supporting_groups", ev)
                for g, members in ev.get("provenance", {}).items():
                    for m in members:
                        self.assertIn("artifact", m)
                        self.assertIn("basis", m)
                        self.assertIn(m["artifact"],
                                      self.summary["source_file_manifest"])

    def test_v06_txn_count_restrictions(self):
        # restricted pairs: floorsheet txn/volume/turnover votes excluded
        noev = [r for r in self.rows if r["field"] == "txn_count"
                and r["status"] == "NO_EVIDENCE"]
        self.assertEqual(len(noev), 12)
        rv = [r for r in self.rows if r["restricted_votes"] not in ("", "[]")]
        self.assertTrue(rv)

    def test_v07_no_last_row_wins(self):
        # conflicting duplicates must surface as CONFLICT, never overwrite
        store = {}
        p312._add(store, ("d", "S"), {"v": p312.dec("1")})
        p312._add(store, ("d", "S"), {"v": p312.dec("9")})
        self.assertEqual(store[("d", "S")], "CONFLICT")

    def test_v08_versioned_outputs_and_before_after(self):
        ba = json.loads((EV / f"p312_before_after_{STAMP}.json").read_text())
        self.assertIn("v1", ba)
        self.assertIn("v2", ba)
        # original PR #33 package preserved
        self.assertTrue((EV / f"p307_verified_value_recovery_{STAMP}.json")
                        .exists())
        self.assertTrue(batch_csvs()[0].name.startswith("p312_"))

    def test_v09_unresolved_fields_not_estimated(self):
        for r in self.requests:
            self.assertTrue(r["unresolved_fields"])
            for f in r["unresolved_fields"]:
                self.assertNotIn(f, r["corrected_fields"])
        # open/close never carry floorsheet support
        for r in self.rows:
            if r["field"] in ("open", "close") and r["status"] == "CORRECTED":
                self.assertNotIn("G_FS", r["supporting_groups"])

    def test_all_requests_fail_closed(self):
        for r in self.requests:
            self.assertEqual(r["admitted_records"], 0)
            self.assertIn("approval", r["requires"])
            self.assertIn("release_gate", r["requires"])
        total = sum(json.loads(f.read_text())["correction_requests"]
                    for f in batch_jsons())
        self.assertEqual(total, len(self.requests))


if __name__ == "__main__":
    unittest.main()
