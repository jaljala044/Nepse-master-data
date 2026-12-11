import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools.historical_gap_audit import turnover_candidates as tc


class TurnoverCandidatesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ledger = [dict(symbol="ABC", security_id="1", trade_date="2025-01-01",
                            turnover_evidence="SOURCE_TURNOVER_MISSING")]

    def source(self, source_id="sample", rows="ABC,1,2025-01-01,100,9,11,10,100\n", **metadata):
        path = self.root / f"{source_id}.csv"
        # Keep a fixed row order independent of set iteration.
        fields = "symbol,security_id,trade_date,amount,low,high,volume,control_amount".split(",")
        path.write_text(",".join(fields) + "\n" + rows)
        return dict(id=source_id, path=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    rows=len(rows.splitlines()), columns={f:f for f in fields}, lineage="fixture-lineage",
                    basis="RAW_UNADJUSTED", coverage="partial", kind="floorsheet", cohort="residual",
                    revision="none") | metadata, path

    def test_partial_evidence_and_gate_separation(self):
        register, observations, counts = tc.reconcile(self.ledger, [], [self.source()])
        self.assertTrue(register[0]["arithmetic_pass"])
        self.assertIn("SESSION_COVERAGE_INCOMPLETE", register[0]["blockers"])
        self.assertEqual(counts["independently_corroborated"], 0)
        self.assertEqual(counts["admitted_records"], 0)
        self.assertFalse(observations[0]["admitted"])

    def test_conflicting_revisions_preserved_deterministically(self):
        a = self.source("old", revision="v1")
        b = self.source("new", "ABC,1,2025-01-01,105,9,11,10,100\n", revision="v2", cohort="primary")
        result = tc.reconcile(self.ledger, [], [a, b])
        self.assertEqual(result, tc.reconcile(self.ledger, [], [b, a]))
        register, observations, counts = result
        self.assertTrue(register[0]["conflict"])
        self.assertEqual(len(observations), 2)
        self.assertEqual(counts["candidate_present"], 1)
        self.assertEqual(counts["current_candidate_missing"], 0)
        self.assertEqual(counts["revision_comparison"]["exact_on_shared_keys"], {"v1": 1, "v2": 0})
        self.assertEqual(counts["observed_cohort_counts"], {"COHORT_OVERLAP": 1})

    def test_duplicate_or_orphan_keys_rejected(self):
        line = "ABC,1,2025-01-01,100,9,11,10,100\n"
        for rows in (line * 2, line.replace(",1,", ",2,"), line.replace("2025-01-01", "2025-01-02")):
            with self.subTest(rows=rows), self.assertRaisesRegex(ValueError, "duplicate, orphan"):
                tc.reconcile(self.ledger, [], [self.source(rows=rows)])

    def test_hash_and_expected_rows_checked(self):
        for meta, error in (({"rows": 2}, "row count"), ({"sha256": "0" * 64}, "SHA-256")):
            with self.subTest(meta=meta), self.assertRaisesRegex(ValueError, error):
                source, path = self.source()
                tc.reconcile(self.ledger, [], [(source | meta, path)])

    def test_invalid_date_decimal_and_zero_not_interpreted_as_no_trade(self):
        for rows in ("ABC,1,2025-02-30,100,9,11,10,100\n",
                     "ABC,1,2025-01-01,NaN,9,11,10,100\n",
                     "ABC,1,2025-01-01,0,9,11,0,100\n"):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                tc.reconcile(self.ledger, [], [self.source(rows=rows)])

    def test_bounds_and_adjusted_input_do_not_clear_blockers(self):
        reg, _, counts = tc.reconcile(self.ledger, [], [self.source(
            rows="ABC,1,2025-01-01,200,9,11,10,100\n", basis="ADJUSTED", kind="mathematical")])
        self.assertIn("TURNOVER_OUTSIDE_OHLCV_BOUNDS", reg[0]["blockers"])
        self.assertIn("RAW_BASIS_UNVERIFIED", reg[0]["blockers"])
        self.assertEqual(counts["arithmetic_pass_keys"], 0)

    def test_owner_bad_revision_rejected_before_join(self):
        path = self.root / "owner.csv"
        path.write_text("older revision")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            tc.reconcile(self.ledger, [], [], path)

    def test_owner_no_trade_keeps_raw_bar_and_fails_closed(self):
        source, _ = self.source()
        row = {"amount":"0", "low":"9", "high":"11", "volume":"10", "reported_open":"9",
               "reported_high":"11", "reported_low":"9", "reported_close":"10", "reported_volume":"10",
               "owner_trade_status":"OWNER_CONFIRMED_NO_TRADE", "owner_ohlc_override":"NULL_NO_TRADE",
               "owner_volume_override":"0", "duplicate_status":"OWNER_RESOLVED_NO_TRADE", "turnover_check":""}
        result = tc.observation(row, source, 2, ("ABC","1","2025-01-01"), owner=True)
        self.assertEqual(result["raw_owner_ohlcv"]["volume"], "10")
        self.assertEqual(result["effective_volume"], "0")
        self.assertIsNone(result["effective_open"])
        self.assertFalse(result["trading_candle"])
        self.assertFalse(result["certified"])

    def test_paths_stay_in_manifest_root(self):
        source, _ = self.source(path="../outside.csv")
        path = self.root / "manifest.json"
        path.write_text(json.dumps({"schema":"nepse-turnover-input/v1", "sources":[source]}))
        with self.assertRaisesRegex(ValueError, "within"):
            tc.load_manifest(path, hashlib.sha256(path.read_bytes()).hexdigest())

    def test_completed_manifest_binds_reports_and_prevents_overwrite(self):
        reg, obs, counts = tc.reconcile(self.ledger, [], [self.source()])
        out = self.root / "report"
        tc.write_reports(out, reg, obs, counts)
        receipt = json.loads((out / "manifest.json").read_bytes())
        for name, digest in receipt["outputs_sha256"].items():
            self.assertEqual(hashlib.sha256((out/name).read_bytes()).hexdigest(), digest)
        with self.assertRaises(FileExistsError):
            tc.write_reports(out, reg, obs, counts)
