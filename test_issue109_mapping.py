"""Regression tests for Issue #109 source-field mapping resolution."""
import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools.historical_gap_audit import issue109_mapping as im


def _write_csv(path: Path, fields, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


class MappingResolutionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.inputs_dir = self.dir / "inputs"
        self.inputs_dir.mkdir()
        self.outdir = self.dir / "package"

        # Universe: 4 keys, all SOURCE_TURNOVER_MISSING in the ledger.
        self.keys = [
            ("AAA", "1", "2020-01-05"),
            ("BBB", "2", "2020-01-06"),
            ("CCC", "3", "2020-01-07"),
            ("DDD", "4", "2020-01-08"),
        ]
        universe_fields = ["symbol", "security_id", "trade_date", "consolidated_status"]
        self.universe = _write_csv(self.inputs_dir / "universe.csv", universe_fields, [
            {"symbol": s, "security_id": i, "trade_date": d,
             "consolidated_status": "MATHEMATICAL_PASS_ONLY"}
            for s, i, d in self.keys])
        ledger_fields = ["symbol", "security_id", "trade_date", "turnover_evidence"]
        ledger_rows = [{"symbol": s, "security_id": i, "trade_date": d,
                        "turnover_evidence": "SOURCE_TURNOVER_MISSING"}
                       for s, i, d in self.keys]
        ledger_rows.append({"symbol": "ZZZ", "security_id": "9", "trade_date": "2020-01-09",
                            "turnover_evidence": "CANONICAL_TURNOVER"})
        self.ledger = _write_csv(self.inputs_dir / "ledger.csv", ledger_fields, ledger_rows)
        # Cohorts: AAA primary, BBB reconciled, CCC+DDD residual.
        self.primary = _write_csv(self.inputs_dir / "primary.csv",
                                  ["symbol", "security_id", "trade_date"],
                                  [{"symbol": "AAA", "security_id": "1", "trade_date": "2020-01-05"}])
        self.reconciled = _write_csv(self.inputs_dir / "reconciled.csv",
                                     ["trade_date", "symbol", "status"],
                                     [{"trade_date": "2020-01-06", "symbol": "BBB", "status": "x"}])
        # Math register covers AAA, BBB, CCC; DDD has no fields at all.
        math_fields = ["symbol", "security_id", "trade_date", "candidate_turnover",
                       "canonical_low", "canonical_high", "canonical_volume"]
        self.math = _write_csv(self.inputs_dir / "math.csv", math_fields, [
            {"symbol": "AAA", "security_id": "1", "trade_date": "2020-01-05",
             "candidate_turnover": "1000", "canonical_low": "9", "canonical_high": "11",
             "canonical_volume": "100"},
            {"symbol": "BBB", "security_id": "2", "trade_date": "2020-01-06",
             "candidate_turnover": "2000", "canonical_low": "19", "canonical_high": "21",
             "canonical_volume": "100"},
            {"symbol": "CCC", "security_id": "3", "trade_date": "2020-01-07",
             "candidate_turnover": "3000", "canonical_low": "29", "canonical_high": "31",
             "canonical_volume": "100"},
        ])
        floor_fields = ["symbol", "security_id", "trade_date", "reconstructed_turnover",
                        "reconstructed_low", "reconstructed_high", "reconstructed_volume"]
        self.floorsheet = _write_csv(self.inputs_dir / "floorsheet.csv", floor_fields, [
            {"symbol": "AAA", "security_id": "1", "trade_date": "2020-01-05",
             "reconstructed_turnover": "1000", "reconstructed_low": "9",
             "reconstructed_high": "11", "reconstructed_volume": "100"},
            {"symbol": "DDD", "security_id": "4", "trade_date": "2020-01-08",
             "reconstructed_turnover": "", "reconstructed_low": "",
             "reconstructed_high": "", "reconstructed_volume": ""},
        ])
        local_fields = ["symbol", "security_id", "trade_date", "local_turnover"]
        self.local = _write_csv(self.inputs_dir / "local.csv", local_fields, [
            {"symbol": "CCC", "security_id": "3", "trade_date": "2020-01-07",
             "local_turnover": "3050"},
            {"symbol": "DDD", "security_id": "4", "trade_date": "2020-01-08",
             "local_turnover": "4000"},
        ])
        self.volume_conflicts = _write_csv(
            self.inputs_dir / "volume_conflicts.csv",
            ["symbol", "security_id", "trade_date", "candidate_volume",
             "canonical_volume", "alternative_matches", "disposition"], [])

        self.inputs = {
            "universe": self.universe, "primary": self.primary,
            "reconciled": self.reconciled, "math": self.math,
            "floorsheet": self.floorsheet, "local": self.local,
            "volume_conflicts": self.volume_conflicts, "ledger": self.ledger,
        }
        self.claims = {"primary": 1, "reconciled": 1, "residual": 2}

    def test_resolve_emits_per_kind_cohort_sources(self):
        report = im.resolve(self.inputs, self.outdir, self.claims)
        self.assertEqual(report["admitted_records"], 0)
        self.assertEqual(report["admitted"], 0)
        self.assertEqual(report["production"], "HOLD")
        manifest = json.loads((self.outdir / "manifest.json").read_text())
        self.assertEqual(manifest["schema"], "nepse-turnover-input/v1")
        by_id = {s["id"]: s for s in manifest["sources"]}
        # AAA primary: math + floorsheet; BBB reconciled: math; CCC residual:
        # math + direct; DDD residual: nothing (floorsheet fields empty,
        # local unjoined, no math row).
        self.assertEqual(by_id["issue109-mathematical-primary-20261211"]["rows"], 1)
        self.assertEqual(by_id["issue109-floorsheet-primary-20261211"]["rows"], 1)
        self.assertEqual(by_id["issue109-mathematical-reconciled-20261211"]["rows"], 1)
        self.assertEqual(by_id["issue109-mathematical-residual-20261211"]["rows"], 1)
        self.assertEqual(by_id["issue109-direct-residual-20261211"]["rows"], 1)
        self.assertNotIn("issue109-floorsheet-residual-20261211", by_id)
        self.assertEqual(report["excluded_keys"], 1)
        excluded = (self.outdir / "excluded_keys.csv").read_text()
        self.assertIn("DDD", excluded)
        pkg = json.loads((self.outdir / "package_manifest.json").read_text())
        self.assertEqual(pkg["admitted_records"], 0)
        self.assertIn("manifest.json", pkg["files"])
        self.assertIn("sources/mathematical_primary.csv", pkg["files"])
        self.assertIn("excluded_keys.csv", pkg["files"])

    def test_hash_mismatch_fails_closed(self):
        bad = (self.inputs_dir / "math.csv", "0" * 64)
        inputs = dict(self.inputs, math=bad)
        with self.assertRaises(ValueError):
            im.resolve(inputs, self.outdir, self.claims)

    def test_universe_ledger_mismatch_fails(self):
        extra = _write_csv(self.inputs_dir / "universe2.csv", ["symbol", "security_id",
                                 "trade_date", "consolidated_status"], [
            {"symbol": "EEE", "security_id": "5", "trade_date": "2020-01-09",
             "consolidated_status": "X"}])
        inputs = dict(self.inputs, universe=extra)
        with self.assertRaises(ValueError):
            im.resolve(inputs, self.outdir, self.claims)

    def test_volume_conflict_excludes_mathematical_source(self):
        vc = _write_csv(self.inputs_dir / "vc.csv",
                        ["symbol", "security_id", "trade_date", "candidate_volume",
                         "canonical_volume", "alternative_matches", "disposition"],
                        [{"symbol": "AAA", "security_id": "1", "trade_date": "2020-01-05",
                          "candidate_volume": "99", "canonical_volume": "100",
                          "alternative_matches": "0", "disposition": "REQUIRES_SOURCE_REVIEW"}])
        inputs = dict(self.inputs, volume_conflicts=vc)
        im.resolve(inputs, self.outdir, self.claims)
        manifest = json.loads((self.outdir / "manifest.json").read_text())
        ids = {s["id"] for s in manifest["sources"]}
        self.assertNotIn("issue109-mathematical-primary-20261211", ids)
        # floorsheet and (for CCC) direct sources are unaffected
        self.assertIn("issue109-floorsheet-primary-20261211", ids)

    def test_output_is_deterministic(self):
        im.resolve(self.inputs, self.outdir, self.claims)
        first = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in self.outdir.rglob("*") if p.is_file()}
        outdir2 = self.dir / "package2"
        im.resolve(self.inputs, outdir2, self.claims)
        second = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in outdir2.rglob("*") if p.is_file()}
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
