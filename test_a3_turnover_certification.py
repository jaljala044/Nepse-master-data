"""A3 P0 turnover certification — adversarial tests.

Covers missing, duplicate, conflicting and altered turnover evidence
for tools/a3_turnover_propagation.py. Synthetic fixtures only.
"""
import json
import tempfile
import unittest
from pathlib import Path

from tools import a3_turnover_propagation as prop


def _write_csv(path, fields, rows):
    import csv
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


class LoaderAdversarialTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_duplicate_sidecar_key_rejected(self):
        p = self.dir / "s.csv"
        _write_csv(p, ["symbol", "security_id", "trade_date",
                       "turnover"],
                   [{"symbol": "AAA", "security_id": "1",
                     "trade_date": "2024-01-02", "turnover": "100"},
                    {"symbol": "AAA", "security_id": "1",
                     "trade_date": "2024-01-02", "turnover": "200"}])
        with self.assertRaises(ValueError):
            prop.load_sidecar(p)

    def test_non_decimal_sidecar_rejected(self):
        for bad in ("", "abc", "NaN", "Infinity"):
            p = self.dir / "s.csv"
            _write_csv(p, ["symbol", "security_id", "trade_date",
                           "turnover"],
                       [{"symbol": "AAA", "security_id": "1",
                         "trade_date": "2024-01-02",
                         "turnover": bad}])
            with self.assertRaises(ValueError, msg=bad):
                prop.load_sidecar(p)

    def test_non_exact_corroboration_verdict_rejected(self):
        p = self.dir / "c.csv"
        _write_csv(p, ["symbol", "security_id", "trade_date",
                       "agent8_source_turnover", "official_turnover",
                       "official_evidence_sha256", "verdict"],
                   [{"symbol": "AAA", "security_id": "1",
                     "trade_date": "2024-01-02",
                     "agent8_source_turnover": "100",
                     "official_turnover": "100",
                     "official_evidence_sha256": "x",
                     "verdict": "MISMATCH"}])
        with self.assertRaises(ValueError):
            prop.load_corroboration(p)

    def test_duplicate_corroboration_key_rejected(self):
        row = {"symbol": "AAA", "security_id": "1",
               "trade_date": "2024-01-02",
               "agent8_source_turnover": "100",
               "official_turnover": "100",
               "official_evidence_sha256": "x",
               "verdict": "EXACT_AGREE"}
        p = self.dir / "c.csv"
        _write_csv(p, list(row), [row, dict(row)])
        with self.assertRaises(ValueError):
            prop.load_corroboration(p)

    def test_unknown_floorsheet_source_rejected(self):
        p = self.dir / "i.jsonl"
        p.write_text(json.dumps({
            "symbol": "AAA", "trade_date": "2024-01-02",
            "source": "madeup", "turnover": "1", "rows": 1}) + "\n")
        with self.assertRaises(ValueError):
            prop.load_fs_index([p])

    def test_duplicate_floorsheet_key_rejected(self):
        row = {"symbol": "AAA", "trade_date": "2024-01-02",
               "source": "kaggle", "turnover": "1", "rows": 1}
        p = self.dir / "i.jsonl"
        p.write_text(json.dumps(row) + "\n" + json.dumps(row) + "\n")
        with self.assertRaises(ValueError):
            prop.load_fs_index([p])

    def test_non_decimal_floorsheet_rejected(self):
        p = self.dir / "i.jsonl"
        p.write_text(json.dumps({
            "symbol": "AAA", "trade_date": "2024-01-02",
            "source": "kaggle", "turnover": "NaN", "rows": 1}) + "\n")
        with self.assertRaises(ValueError):
            prop.load_fs_index([p])


class ClassifyTests(unittest.TestCase):
    def _fs(self, **kw):
        slot = {}
        for src, val in kw.items():
            slot[src] = (prop.dec(val), 3)
        return slot

    def test_missing_never_gets_value(self):
        rec = prop.classify(("AAA", "1", "2024-01-02"),
                            "SOURCE_TURNOVER_MISSING", {}, {}, {})
        self.assertEqual(rec["turnover_status"], "MISSING")
        self.assertEqual(rec["turnover_value"], "")

    def test_missing_single_floorsheet_source_no_candidate(self):
        fsidx = {("AAA", "2024-01-02"): self._fs(kaggle="100")}
        rec = prop.classify(("AAA", "1", "2024-01-02"),
                            "SOURCE_TURNOVER_MISSING", {}, {}, fsidx)
        self.assertEqual(rec["turnover_status"], "MISSING")
        self.assertEqual(rec["floorsheet_candidate"], "")

    def test_missing_two_agreeing_sources_candidate_only(self):
        fsidx = {("AAA", "2024-01-02"):
                 self._fs(kaggle="100.0", hf="100")}
        rec = prop.classify(("AAA", "1", "2024-01-02"),
                            "SOURCE_TURNOVER_MISSING", {}, {}, fsidx)
        self.assertEqual(rec["turnover_status"], "MISSING")
        self.assertEqual(rec["turnover_value"], "")
        self.assertEqual(rec["floorsheet_candidate"], "100")

    def test_missing_conflicting_sources_no_candidate(self):
        fsidx = {("AAA", "2024-01-02"):
                 self._fs(kaggle="100", hf="200")}
        rec = prop.classify(("AAA", "1", "2024-01-02"),
                            "SOURCE_TURNOVER_MISSING", {}, {}, fsidx)
        self.assertEqual(rec["floorsheet_candidate"], "")

    def test_bijection_violation_fails_closed(self):
        rec = prop.classify(("AAA", "1", "2024-01-02"),
                            "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            {}, {}, {})
        self.assertEqual(rec["turnover_status"], "BIJECTION_VIOLATION")
        self.assertEqual(rec["turnover_value"], "")

    def test_corroborated_official_exact(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100.00")}
        corr = {key: prop.dec("100")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, corr, {})
        self.assertEqual(rec["turnover_status"], "CORROBORATED_OFFICIAL")
        self.assertEqual(rec["turnover_value"], "100")

    def test_corroboration_conflict(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100")}
        corr = {key: prop.dec("101")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, corr, {})
        self.assertEqual(rec["turnover_status"],
                         "CORROBORATION_CONFLICT")

    def test_floorsheet_single_agreement(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100")}
        fsidx = {("AAA", "2024-01-02"): self._fs(kaggle="100.0")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, {}, fsidx)
        self.assertEqual(rec["turnover_status"],
                         "CORROBORATED_FLOORSHEET")

    def test_floorsheet_conflict_when_disagree(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100")}
        fsidx = {("AAA", "2024-01-02"):
                 self._fs(kaggle="200", hf="100")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, {}, fsidx)
        # hf agrees -> corroborated, kaggle conflict recorded in sources
        self.assertEqual(rec["turnover_status"],
                         "CORROBORATED_FLOORSHEET")
        fsidx2 = {("AAA", "2024-01-02"):
                  self._fs(kaggle="200", hf="300")}
        rec2 = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                             side, {}, fsidx2)
        self.assertEqual(rec2["turnover_status"], "FLOORSHEET_CONFLICT")

    def test_rounding_variance_not_agreement(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100.6")}
        fsidx = {("AAA", "2024-01-02"):
                 self._fs(kaggle="100.55", hf="100.55",
                          chukul="100.55")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, {}, fsidx)
        self.assertEqual(rec["turnover_status"], "ROUNDING_VARIANCE")

    def test_rounding_requires_mutual_consistency(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100.6")}
        # sources disagree with each other -> not rounding variance
        fsidx = {("AAA", "2024-01-02"):
                 self._fs(kaggle="100.55", hf="105.55")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, {}, fsidx)
        self.assertEqual(rec["turnover_status"], "FLOORSHEET_CONFLICT")

    def test_large_variance_is_conflict(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100")}
        fsidx = {("AAA", "2024-01-02"):
                 self._fs(kaggle="101", hf="101")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, {}, fsidx)
        self.assertEqual(rec["turnover_status"], "FLOORSHEET_CONFLICT")

    def test_single_source_default(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, {}, {})
        self.assertEqual(rec["turnover_status"], "SINGLE_SOURCE")
        self.assertEqual(rec["turnover_value"], "100")


class OverlayIntegrityTests(unittest.TestCase):
    def test_sidecar_orphan_surfaced(self):
        ledger = [("AAA", "1", "2024-01-02",
                   "SOURCE_TURNOVER_MISSING")]
        sidecar = {("AAA", "1", "2024-01-03"): prop.dec("5")}
        out, counts, orphans = prop.build_overlay(
            ledger, sidecar, {}, {}, "deadbeef")
        self.assertEqual(orphans, [("AAA", "1", "2024-01-03")])
        self.assertEqual(counts["MISSING"], 1)

    def test_overlay_row_count_equals_ledger(self):
        ledger = [("A", "1", "2024-01-01",
                   "SOURCE_TURNOVER_MISSING"),
                  ("B", "2", "2024-01-02",
                   "SOURCE_TURNOVER_PRESENT_NOT_CARRIED")]
        sidecar = {("B", "2", "2024-01-02"): prop.dec("7")}
        out, counts, orphans = prop.build_overlay(
            ledger, sidecar, {}, {}, "x")
        self.assertEqual(len(out), 2)
        self.assertFalse(orphans)
        self.assertEqual(counts["SINGLE_SOURCE"], 1)


if __name__ == "__main__":
    unittest.main()
