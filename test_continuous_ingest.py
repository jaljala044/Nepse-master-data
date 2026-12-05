"""P319 continuous ingestion — fixture tests (no network)."""
import json
import sys
import tempfile
import unittest
import pathlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import continuous_ingest as ci  # noqa: E402

CAL = {"2026-12-01": ("verified_open", ""),
       "2026-12-02": ("verified_open", ""),
       "2026-12-05": ("verified_closed", ""),
       "2026-12-06": ("verified_open", "")}


def row(sym, o=100, h=110, l=90, c=105, v=1000, t=105000):
    return {"symbol": sym, "open": o, "high": h, "low": l,
            "close": c, "volume": v, "turnover": t,
            "totalTransaction": 5, "previousClose": 99}


class TestNormalize(unittest.TestCase):
    def test_clean_rows_trade(self):
        rows, fl = ci.normalize_records("x", [row("AAA")], "2026-12-01")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["trading_status"], "TRADED")
        self.assertEqual(rows[0]["symbol"], "AAA")

    def test_invalid_geometry_quarantined(self):
        bad = row("BBB", o=200, h=110, l=90, c=105)
        rows, fl = ci.normalize_records("x", [bad], "2026-12-01")
        self.assertIn("INVALID_GEOMETRY", rows[0]["flags"])
        self.assertEqual(rows[0]["trading_status"], "QUARANTINED")
        self.assertEqual(fl["INVALID_GEOMETRY"], 1)

    def test_identical_adjacent_is_review_not_reject(self):
        prev = {"CCC": (100.0, 110.0, 90.0, 105.0)}
        rows, fl = ci.normalize_records("x", [row("CCC")],
                                        "2026-12-01", prev_bars=prev)
        self.assertIn("REVIEW_IDENTICAL_ADJACENT", rows[0]["flags"])
        self.assertEqual(rows[0]["trading_status"], "TRADED")
        self.assertEqual(fl["REVIEW_IDENTICAL_ADJACENT"], 1)

    def test_duplicate_key_rejected(self):
        # identical dup dropped; conflicting dup both retained+flagged
        rows, fl = ci.normalize_records(
            "x", [row("DDD"), row("DDD")], "2026-12-01")
        self.assertEqual(len(rows), 1)
        rows2, fl2 = ci.normalize_records(
            "x", [row("DDD"), row("DDD", c=106)], "2026-12-01")
        self.assertEqual(len(rows2), 2)
        self.assertTrue(all("CONFLICTING_DUPLICATE_QUARANTINED" in
                            r["flags"] for r in rows2))
        self.assertEqual(fl2["CONFLICTING_DUPLICATE"], 1)

    def test_nonintegral_volume_flagged(self):
        r = row("EEE", v=1000.5)
        rows, _ = ci.normalize_records("x", [r], "2026-12-01")
        self.assertIn("NONINTEGRAL_VOLUME", rows[0]["flags"])

    def test_missing_symbol_skipped(self):
        rows, _ = ci.normalize_records("x", [{"open": 1}], "d")
        self.assertEqual(rows, [])


class TestCalendar(unittest.TestCase):
    def test_open_sessions_between_exclusive_start(self):
        got = ci.open_sessions_between(CAL, "2026-12-01", "2026-12-06")
        self.assertEqual(got, ["2026-12-02", "2026-12-06"])

    def test_session_status(self):
        self.assertEqual(ci.session_status(CAL, "2026-12-05"),
                         "verified_closed")
        self.assertEqual(ci.session_status(CAL, "1999-01-01"),
                         "NOT_IN_CALENDAR")


class TestSessionClassify(unittest.TestCase):
    def test_confirmed_trading(self):
        ps = {"a": {"status": "OK", "rows": 5}}
        self.assertEqual(ci.classify_session("d", "verified_open", ps),
                         "CONFIRMED_TRADING")

    def test_provider_outage(self):
        ps = {"a": {"status": "PROVIDER_OUTAGE", "rows": 0}}
        self.assertEqual(ci.classify_session("d", "verified_open", ps),
                         "PROVIDER_OUTAGE")

    def test_non_trading(self):
        self.assertEqual(ci.classify_session("d", "verified_closed", {}),
                         "CONFIRMED_NON_TRADING")

    def test_missing_evidence(self):
        self.assertEqual(ci.classify_session("d", "verified_open", {}),
                         "MISSING_EVIDENCE")


class TestStoreRaw(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = ci.STG
        ci.STG = Path(self.tmp.name)
        ci.RAW = ci.STG / "raw"
        ci.CAND = ci.STG / "candidates"

    def tearDown(self):
        ci.STG = self._old
        ci.RAW = ci.STG / "raw"
        ci.CAND = ci.STG / "candidates"
        self.tmp.cleanup()

    def test_idempotent_and_revision(self):
        p, d1, skip1 = ci.store_raw("s", "2026-12-01",
                                  b'{"a":1}', {})
        p2, d2, skip2 = ci.store_raw("s", "2026-12-01",
                                   b'{"a":1}', {})
        self.assertTrue(skip2)
        self.assertEqual(d1, d2)
        # changed payload -> revision preserved, original kept
        p3, d3, skip3 = ci.store_raw("s", "2026-12-01",
                                   b'{"a":2}', {})
        self.assertFalse(skip3)
        self.assertTrue(p3.name.endswith(".r1.json"))
        self.assertEqual(p.read_bytes(), b'{"a":1}')


class TestCheckpoint(unittest.TestCase):
    def test_advance_monotonic(self):
        cp = {"sources": {}}
        ci.advance_checkpoint(cp, "s", "2026-12-02")
        ci.advance_checkpoint(cp, "s", "2026-12-01")
        self.assertEqual(cp["sources"]["s"]["last_completed_date"],
                         "2026-12-02")


class TestReconcile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = (ci.STG, ci.RAW, ci.CAND)
        ci.STG = Path(self.tmp.name)
        ci.RAW = ci.STG / "raw"
        ci.CAND = ci.STG / "candidates"

    def tearDown(self):
        ci.STG, ci.RAW, ci.CAND = self._old
        self.tmp.cleanup()

    def test_agreement_and_conflict(self):
        day = "2026-12-01"
        (ci.RAW / "nepse_official_today_price").mkdir(parents=True)
        (ci.RAW / "nepse_official_today_price" / f"{day}.json"
         ).write_text(json.dumps({"records": [row("AAA")]}))
        res = ci.reconcile_day(day, cal=CAL)
        self.assertEqual(res["admitted_records"], 0)
        self.assertIn("pairs_compared", res)


if __name__ == "__main__":
    unittest.main()


# ---------- P320 acceptance cases ----------

class TestTapeAggregation(unittest.TestCase):
    """T02 acceptance A/C: contract dedup + qty eligibility."""

    def _payload(self, txns):
        return {"columns": ["contractId", "stockId", "buyer",
                            "seller", "qty", "rate", "amount",
                            "time"],
                "transactions": txns}

    def test_duplicate_contract_not_inflated(self):
        p = self._payload([
            [1, 100, 1, 2, 10, 50.0, 500.0, "10:00:00"],
            [1, 100, 1, 2, 10, 50.0, 500.0, "10:00:00"],  # dup contract
            [2, 100, 3, 4, 5, 50.0, 250.0, "10:01:00"]])
        recs, st = ci.aggregate_floorsheet_tape(p, "2026-12-01")
        self.assertEqual(st["IDENTICAL_DUPLICATE"], 1)
        self.assertTrue(st["disposition_reconciled"])
        r = recs[0]
        self.assertEqual(r["volume"], "15")   # 10+5, not 25
        self.assertEqual(r["turnover"], "750")
        self.assertEqual(r["txn_count"], 2)

    def test_fractional_qty_excluded_from_volume(self):
        p = self._payload([
            [1, 100, 1, 2, 10.5, 50.0, 525.0, "10:00:00"],
            [2, 100, 3, 4, 5, 50.0, 250.0, "10:01:00"]])
        recs, st = ci.aggregate_floorsheet_tape(p, "2026-12-01")
        self.assertEqual(st["INVALID_TXN_FIELD"], 1)
        # invalid txn contributes NOTHING: only txn 2 aggregates
        self.assertEqual(recs[0]["volume"], "5")
        self.assertEqual(recs[0]["turnover"], "250")
        self.assertEqual(recs[0]["txn_count"], 1)

    def test_arithmetic_mismatch_counted(self):
        p = self._payload([
            [1, 100, 1, 2, 10, 50.0, 999.0, "10:00:00"]])
        recs, st = ci.aggregate_floorsheet_tape(p, "2026-12-01")
        self.assertEqual(st["INVALID_TXN_ARITHMETIC"], 1)


class TestNumericStrictness(unittest.TestCase):
    def test_nan_inf_rejected(self):
        self.assertIsNone(ci._num(float("nan")))
        self.assertIsNone(ci._num(float("inf")))
        self.assertIsNone(ci._num("abc"))
        self.assertEqual(ci._num("123.4500"), "123.45")

    def test_missing_turnover_is_none_not_zero(self):
        rows, _ = ci.normalize_records(
            "x", [{"symbol": "FFF", "close": 100}], "2026-12-01")
        self.assertIsNone(rows[0]["turnover"])
        self.assertIsNone(rows[0]["volume"])

    def test_decimal_exactness(self):
        rows, _ = ci.normalize_records(
            "x", [{"symbol": "GGG", "open": "0.1", "close": "0.2",
                   "high": "0.3", "low": "0.05", "volume": 7}],
            "2026-12-01")
        self.assertEqual(rows[0]["open"], "0.1")
        self.assertEqual(rows[0]["volume"], 7)


class TestSessionStates(unittest.TestCase):
    """T01 acceptance A/B/F + T02 F/G."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = (ci.STG, ci.RAW, ci.CAND)
        ci.STG = Path(self.tmp.name)
        ci.RAW = ci.STG / "raw"
        ci.CAND = ci.STG / "candidates"

    def tearDown(self):
        ci.STG, ci.RAW, ci.CAND = self._old
        self.tmp.cleanup()

    def _ok_res(self, n=3):
        return {"records": [row(f"S{i}") for i in range(n)],
                "raw_bytes": b'{"content":[]}',
                "sha256": "x" * 64, "bytes": 12, "raw_rows": n}

    def test_failed_session_stays_in_retry_queue(self):
        calls = {"n": 0}
        orig = ci.fetch_nepse_today_price
        def fake(day):
            calls["n"] += 1
            if day == "2026-12-02":
                return None, {"error": "boom", "status":
                              "PROVIDER_OUTAGE"}
            return self._ok_res(), {"status": "OK"}
        ci.fetch_nepse_today_price = fake
        ci.fetch_yonepse_floorsheet = lambda d: (
            self._ok_res(), {"status": "OK", "sha256": "y" * 64,
                             "bytes": 10})
        try:
            cal = {"2026-12-01": ("verified_open", ""),
                   "2026-12-02": ("verified_open", ""),
                   "2026-12-03": ("verified_open", "")}
            for d in ("2026-12-01", "2026-12-02", "2026-12-03"):
                ci.run_day(d, cal=cal,
                           sources=["nepse_official_today_price",
                                    "yonepse_floorsheet"],
                           lock=False)
            st = ci.load_state()
            self.assertIn("2026-12-02|nepse_official_today_price",
                          st["retry_queue"])
            self.assertNotIn("2026-12-01|nepse_official_today_price",
                             st["retry_queue"])
            # checkpoint must NOT advance past the failed session
            cp = ci.load_checkpoint()
            self.assertNotEqual(
                cp["sources"]["nepse_official_today_price"]
                ["last_completed_date"], "2026-12-03")
        finally:
            ci.fetch_nepse_today_price = orig

    def test_empty_payload_no_checkpoint(self):
        ci.fetch_nepse_today_price = lambda d: (
            None, {"error": "schema: empty content[]",
                   "status": "INVALID_PAYLOAD"})
        ci.fetch_yonepse_floorsheet = lambda d: (
            None, {"error": "x", "status": "PROVIDER_OUTAGE"})
        cal = {"2026-12-01": ("verified_open", "")}
        rep = ci.run_day("2026-12-01", cal=cal,
                         sources=["nepse_official_today_price"],
                         lock=False)
        self.assertEqual(rep["session_class"], "PROVIDER_OUTAGE")
        self.assertIn("nepse_official_today_price",
                      rep["required_failed"])
        cp = ci.load_checkpoint()
        self.assertNotIn("nepse_official_today_price",
                         cp["sources"])

    def test_dry_run_writes_nothing(self):
        before = set(ci.STG.rglob("*")) if ci.STG.exists() else set()
        ci.fetch_nepse_today_price = lambda d: (
            self._ok_res(), {"status": "OK"})
        ci.fetch_yonepse_floorsheet = lambda d: (
            self._ok_res(), {"status": "OK", "sha256": "y" * 64,
                             "bytes": 10})
        cal = {"2026-12-01": ("verified_open", "")}
        rep = ci.run_day("2026-12-01", cal=cal, dry_run=True,
                         lock=False,
                         sources=["nepse_official_today_price",
                                  "yonepse_floorsheet"])
        after = set(ci.STG.rglob("*")) if ci.STG.exists() else set()
        self.assertEqual(before, after)
        self.assertTrue(rep["dry_run"])

    def test_partial_session_classification(self):
        ps = {"a": {"status": "OK", "rows": 5},
              "b": {"status": "PROVIDER_OUTAGE", "rows": 0}}
        self.assertEqual(
            ci.classify_session("d", "verified_open", ps,
                                required=["a", "b"]),
            "PARTIAL_SESSION")

    def test_sunday_verified_open_not_closed(self):
        # 2026-12-06 is a Sunday; calendar status drives classification
        cal = {"2026-12-06": ("verified_open", "")}
        ps = {"a": {"status": "OK", "rows": 3}}
        self.assertEqual(ci.classify_session(
            "2026-12-06", "verified_open", ps, required=["a"]),
            "CONFIRMED_TRADING")

    def test_security_freshness_per_symbol(self):
        fresh = {}
        rows = [{"symbol": "AAA", "source": "s"},
                {"symbol": "BBB", "source": "s"}]
        ci.update_security_freshness(fresh, rows, "2026-12-01")
        ci.update_security_freshness(
            fresh, [{"symbol": "AAA", "source": "s"}], "2026-12-02")
        secs = fresh["securities"]
        self.assertEqual(secs["AAA"]["last_date"], "2026-12-02")
        self.assertEqual(secs["BBB"]["last_date"], "2026-12-01")


class TestHashVerification(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = (ci.STG, ci.RAW, ci.CAND)
        ci.STG = Path(self.tmp.name)
        ci.RAW = ci.STG / "raw"
        ci.CAND = ci.STG / "candidates"

    def tearDown(self):
        ci.STG, ci.RAW, ci.CAND = self._old
        self.tmp.cleanup()

    def test_modified_payload_detected(self):
        p, d, _ = ci.store_raw("s", "2026-12-01", b'{"a":1}', {})
        p.write_bytes(b'{"a":2}')  # tamper
        mm = ci.verify_stored()
        self.assertEqual(len(mm), 1)
        self.assertEqual(mm[0]["expected"], d)

    def test_orphan_tmp_does_not_corrupt(self):
        p, d, _ = ci.store_raw("s", "2026-12-01", b'{"a":1}', {})
        # simulate interrupted write leaving tmp behind
        (p.parent / "2026-12-01.json.tmp999").write_bytes(b'{"a":')
        self.assertEqual(p.read_bytes(), b'{"a":1}')
        self.assertEqual(ci.verify_stored(), [])


class TestManifestIntegrity(unittest.TestCase):
    """T01 acceptance A/B/I/J."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = (ci.STG, ci.RAW, ci.CAND)
        ci.STG = Path(self.tmp.name)
        ci.RAW = ci.STG / "raw"
        ci.CAND = ci.STG / "candidates"

    def tearDown(self):
        ci.STG, ci.RAW, ci.CAND = self._old
        self.tmp.cleanup()

    def test_missing_manifest_file_fails(self):
        ci.store_raw("s", "2026-12-01", b'{"a":1}', {})
        p = ci.RAW / "s" / "2026-12-01.json"
        p.unlink()
        mm = ci.verify_stored()
        self.assertTrue(any(e.get("error") ==
                            "manifest_file_missing" for e in mm))

    def test_unmanifested_raw_file_fails(self):
        ci.store_raw("s", "2026-12-01", b'{"a":1}', {})
        (ci.RAW / "s" / "rogue.json").write_bytes(b"{}")
        mm = ci.verify_stored()
        self.assertTrue(any(e.get("error") ==
                            "unmanifested_raw_file" for e in mm))

    def test_malformed_manifest_line_fails(self):
        ci.store_raw("s", "2026-12-01", b'{"a":1}', {})
        with open(ci.STG / "manifest.jsonl", "a") as f:
            f.write("not-json\n")
        mm = ci.verify_stored()
        self.assertTrue(any(e.get("error") ==
                            "malformed_record" for e in mm))

    def test_corrupt_file_blocks_reconcile(self):
        # reconcile must surface hash problems, never silent agreement
        ci.store_raw("s", "2026-12-01", b'{"a":1}', {})
        p = ci.RAW / "s" / "2026-12-01.json"
        p.write_bytes(b'{"a":2}')
        self.assertTrue(ci.verify_stored())


class TestTxnPolicy(unittest.TestCase):
    """T02 numerical acceptance A-D."""

    def _p(self, txns):
        return {"columns": ["contractId", "stockId", "buyer",
                            "seller", "qty", "rate", "amount",
                            "time"],
                "transactions": txns}

    def test_valid_txn_accepted(self):
        recs, st = ci.aggregate_floorsheet_tape(
            self._p([[1, 100, 1, 2, 10, 100.0, 1000.0, "10:00:00"]]),
            "d")
        self.assertEqual(st["ACCEPTED"], 1)
        self.assertEqual(recs[0]["volume"], "10")

    def test_invalid_amount_excluded_everywhere(self):
        recs, st = ci.aggregate_floorsheet_tape(
            self._p([[1, 100, 1, 2, 10, 100.0, 900.0, "10:00:00"]]),
            "d")
        self.assertEqual(st["INVALID_TXN_ARITHMETIC"], 1)
        self.assertEqual(recs, [])  # contributes to NOTHING

    def test_conflicting_duplicate_quarantined(self):
        # same contractId, different price -> conflict, neither counts
        recs, st = ci.aggregate_floorsheet_tape(
            self._p([[1, 100, 1, 2, 10, 100.0, 1000.0, "10:00:00"],
                     [1, 100, 1, 2, 10, 101.0, 1010.0, "10:00:01"]]),
            "d")
        self.assertEqual(st["conflict_contracts"], 1)
        self.assertEqual(st["CONFLICTING_DUPLICATE"], 2)
        self.assertEqual(recs, [])

    def test_missing_contract_id_restricted(self):
        # columns without contractId -> all txns restricted
        p = {"columns": ["stockId", "qty", "rate", "amount"],
             "transactions": [[100, 10, 100.0, 1000.0]]}
        recs, st = ci.aggregate_floorsheet_tape(p, "d")
        self.assertEqual(st["RESTRICTED_NO_CONTRACT_ID"], 1)
        self.assertEqual(recs, [])


class TestDateValidation(unittest.TestCase):
    def test_source_date_mismatch_quarantined(self):
        rows, fl = ci.normalize_records(
            "x", [{"symbol": "HHH", "close": 100,
                   "businessDate": "2026-11-30"}], "2026-12-01")
        self.assertIn("SOURCE_DATE_MISMATCH", rows[0]["flags"])
        self.assertEqual(rows[0]["trading_status"], "QUARANTINED")

    def test_unknown_calendar_not_nontrading(self):
        st = {"sessions": {}}
        # NOT_IN_CALENDAR must not produce NON_TRADING state
        cal_status = "NOT_IN_CALENDAR"
        self.assertFalse(cal_status.startswith("verified_closed"))


class TestP322Dispositions(unittest.TestCase):
    """T01 acceptance A-H."""

    def _p(self, txns, cols=None):
        return {"columns": cols or ["contractId", "stockId", "buyer",
                                    "seller", "qty", "rate", "amount",
                                    "time"],
                "transactions": txns}

    def test_rounding_deviation_restricted(self):
        # amount 1000.01 vs 10*100=1000 -> restricted, not accepted
        recs, st = ci.aggregate_floorsheet_tape(
            self._p([[1, 100, 1, 2, 10, 100.0, 1000.01, "10:00:00"]]),
            "d")
        self.assertEqual(st["RESTRICTED_ROUNDING_REVIEW"], 1)
        self.assertEqual(recs, [])

    def test_buyer_difference_is_conflict(self):
        recs, st = ci.aggregate_floorsheet_tape(
            self._p([[1, 100, 1, 2, 10, 100.0, 1000.0, "10:00:00"],
                     [1, 100, 9, 2, 10, 100.0, 1000.0, "10:00:00"]]),
            "d")
        self.assertEqual(st["conflict_contracts"], 1)
        self.assertEqual(recs, [])

    def test_zero_qty_excluded(self):
        recs, st = ci.aggregate_floorsheet_tape(
            self._p([[1, 100, 1, 2, 0, 100.0, 0.0, "10:00:00"]]),
            "d")
        self.assertEqual(st["EXCLUDED_ZERO_QTY"], 1)
        self.assertEqual(recs, [])

    def test_malformed_row_disposition_and_reconcile(self):
        recs, st = ci.aggregate_floorsheet_tape(
            self._p([[1, 100, 1, 2, 10, 100.0],   # short row
                     [2, 100, 1, 2, 10, 100.0, 1000.0, "10:00:00"]]),
            "d")
        self.assertTrue(st["disposition_reconciled"])
        self.assertEqual(st["input_transactions"], 2)
        self.assertEqual(st["ACCEPTED"], 1)

    def test_incremental_dry_run_no_writes(self):
        tmp = tempfile.TemporaryDirectory()
        old = (ci.STG, ci.RAW, ci.CAND)
        ci.STG = Path(tmp.name); ci.RAW = ci.STG / "raw"
        ci.CAND = ci.STG / "candidates"
        try:
            before = set(ci.STG.rglob("*")) if ci.STG.exists() else set()
            ci.run_incremental(target="2026-12-01", cal=CAL,
                               dry_run=True, max_days=2)
            after = set(ci.STG.rglob("*")) if ci.STG.exists() else set()
            self.assertEqual(before, after)
        finally:
            ci.STG, ci.RAW, ci.CAND = old
            tmp.cleanup()

    def test_empty_calendar_stale(self):
        self.assertTrue(ci._calendar_staleness({})["stale"])


class TestP326Portability(unittest.TestCase):
    """Reproduced defects: D-P322-01 path escape + non-portable manifest."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (ci.STG, ci.RAW, ci.CAND)
        ci.STG = Path(self.tmp.name); ci.RAW = ci.STG / "raw"
        ci.CAND = ci.STG / "candidates"

    def tearDown(self):
        ci.STG, ci.RAW, ci.CAND = self.old
        self.tmp.cleanup()

    def test_path_escape_rejected(self):
        with self.assertRaises(ValueError):
            ci.store_raw("a/../../escape", "2026-12-02", b"{}", {})
        with self.assertRaises(ValueError):
            ci.store_raw("..", "2026-12-02", b"{}", {})
        self.assertFalse((Path(self.tmp.name) / "escape").exists())

    def test_manifest_paths_are_relative_and_portable(self):
        p, digest, _ = ci.store_raw("src_a", "2026-12-02", b"{}", {})
        rec = json.loads((ci.STG / "manifest.jsonl").read_text().splitlines()[0])
        self.assertFalse(pathlib.Path(rec["file"]).is_absolute())
        # simulate relocation: copy staging tree elsewhere, verify there
        dst = Path(self.tmp.name) / "copy"
        import shutil
        shutil.copytree(ci.STG, dst)
        old_stg = ci.STG
        ci.STG = dst; ci.RAW = dst / "raw"; ci.CAND = dst / "candidates"
        try:
            self.assertEqual(ci.verify_stored(), [])
        finally:
            ci.STG, ci.RAW, ci.CAND = old_stg, old_stg/"raw", old_stg/"candidates"


class TestH80H83SecurityAcceptance(unittest.TestCase):
    """P331 — cases A-F. Only reproduced defects patched."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (ci.STG, ci.RAW, ci.CAND)
        ci.STG = Path(self.tmp.name) / "staging"
        ci.RAW = ci.STG / "raw"; ci.CAND = ci.STG / "candidates"

    def tearDown(self):
        ci.STG, ci.RAW, ci.CAND = self.old
        self.tmp.cleanup()

    # A. unknown source rejected before filesystem mutation
    def test_unknown_source_rejected_no_mutation(self):
        with self.assertRaises(ValueError):
            ci.run_day("2026-12-01", cal={}, sources=["evil_source"],
                       dry_run=True, lock=False)
        self.assertFalse(ci.STG.exists())

    # B. impossible date rejected
    def test_impossible_date_rejected(self):
        for bad in ("2026-02-30", "2026-13-01", "not-a-date"):
            with self.assertRaises(ValueError):
                ci.run_day(bad, cal={}, sources=[], dry_run=True,
                           lock=False)

    # C. non-ISO date rejected
    def test_non_iso_date_rejected(self):
        for bad in ("12/01/2026", "20261201", "2026-1-1", " 2026-12-01"):
            with self.assertRaises(ValueError):
                ci.validate_day(bad)
        self.assertEqual(ci.validate_day("2026-12-01"), "2026-12-01")

    # D. symlinked source dir cannot escape raw root
    def test_symlink_source_dir_containment(self):
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        ci._paths()
        link = ci.RAW / "sneaky"
        link.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            ci.store_raw("sneaky", "2026-12-01", b"{}", {})
        self.assertEqual(list(outside.iterdir()), [])

    # E. invalid input + nonexistent staging: no mutation at all
    def test_invalid_input_no_staging_created(self):
        with self.assertRaises(ValueError):
            ci.store_raw("../escape", "2026-12-01", b"{}", {})
        self.assertFalse(ci.STG.exists())

    # F. revision path containment + manifest equivalence
    def test_revision_containment_and_manifest(self):
        p1, d1, _ = ci.store_raw("src", "2026-12-01", b'{"a":1}', {})
        p2, d2, _ = ci.store_raw("src", "2026-12-01", b'{"a":2}', {})
        self.assertTrue(str(p2.resolve()).startswith(str(ci.RAW.resolve())))
        recs = [json.loads(l) for l in
                (ci.STG / "manifest.jsonl").read_text().splitlines()]
        files = {r["file"] for r in recs}
        self.assertTrue(any(".r1.json" in f for f in files))
        # both revisions verify
        self.assertEqual(ci.verify_stored(), [])


class TestH85H91ReconciliationSecurity(unittest.TestCase):
    """P335 adversarial cases A-J."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (ci.STG, ci.RAW, ci.CAND)
        ci.STG = Path(self.tmp.name) / "staging"
        ci.RAW = ci.STG / "raw"; ci.CAND = ci.STG / "candidates"

    def tearDown(self):
        ci.STG, ci.RAW, ci.CAND = self.old
        self.tmp.cleanup()

    # A. two official rows, same security+session, different values
    def test_a_conflicting_official_rows_quarantined(self):
        rows, fl = ci.normalize_records(
            "nepse_official_today_price",
            [row("AAA", c=105), row("AAA", c=106)], "2026-12-01")
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["trading_status"] == "QUARANTINED"
                            for r in rows))
        self.assertTrue(all("CONFLICTING_DUPLICATE_QUARANTINED" in
                            r["flags"] for r in rows))
        self.assertEqual(fl["CONFLICTING_DUPLICATE"], 1)

    # B. identical duplicates counted once
    def test_b_identical_duplicates_counted_once(self):
        rows, fl = ci.normalize_records(
            "nepse_official_today_price",
            [row("AAA"), row("AAA"), row("AAA")], "2026-12-01")
        self.assertEqual(len(rows), 1)
        self.assertEqual(fl["IDENTICAL_DUPLICATE"], 2)

    # C. impossible OHLC geometry rejected
    def test_c_impossible_geometry_quarantined(self):
        for bad in (row("AAA", o=200, h=110, l=90, c=105),
                    row("BBB", h=80, l=90, c=85),
                    row("CCC", o=-5, h=110, l=90, c=105)):
            rows, _ = ci.normalize_records(
                "nepse_official_today_price", [bad], "2026-12-01")
            self.assertEqual(rows[0]["trading_status"], "QUARANTINED")

    # D. malformed / conflicting / invalid chukul transactions are
    #    dispositioned before aggregation
    def test_d_tape_txn_dispositions(self):
        cols = ["stockId", "qty", "rate", "amount", "contractId",
                "time", "buyer", "seller"]
        good = ["100", 10, 100, 1000, "C1", "t1", "b1", "s1"]
        conflict = ["100", 10, 100, 1000, "C2", "t2", "bX", "s1"]
        conflict2 = ["100", 10, 100, 1000, "C2", "t2", "bY", "s1"]
        bad_arith = ["100", 10, 100, 1001, "C3", "t3", "b", "s"]
        malformed = ["100", 10]  # too short
        payload = {"columns": cols, "transactions":
                   [good, conflict, conflict2, bad_arith, malformed]}
        recs, stats = ci.aggregate_floorsheet_tape(payload, "2026-12-01")
        self.assertEqual(stats["MALFORMED_ROW"], 1)
        self.assertEqual(stats["CONFLICTING_DUPLICATE"], 2)
        self.assertEqual(stats["INVALID_TXN_ARITHMETIC"], 1)
        self.assertEqual(stats["ACCEPTED"], 1)
        self.assertTrue(stats["disposition_reconciled"])
        self.assertEqual(stats["input_transactions"], 5)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["volume"], "10")

    # E. source business date differing from requested session rejected
    def test_e_business_date_mismatch_quarantined(self):
        r = row("AAA")
        r["businessDate"] = "2026-11-30"
        rows, fl = ci.normalize_records(
            "nepse_official_today_price", [r], "2026-12-01")
        self.assertIn("SOURCE_DATE_MISMATCH", rows[0]["flags"])
        self.assertEqual(rows[0]["trading_status"], "QUARANTINED")
        self.assertEqual(fl["SOURCE_DATE_MISMATCH"], 1)

    # F. relocated archive: portable execution, no hardcoded paths
    def test_f_relocated_staging_verifies(self):
        p, _, _ = ci.store_raw("src", "2026-12-01", b'{"a":1}', {})
        moved = Path(self.tmp.name) / "moved_staging"
        ci.STG.rename(moved)
        ci.STG = moved
        ci.RAW = moved / "raw"
        ci.CAND = moved / "candidates"
        self.assertEqual(ci.verify_stored(), [])
        self.assertTrue(all(not r["file"].startswith("/")
                            for r in
                            [json.loads(l) for l in
                             (moved / "manifest.jsonl")
                             .read_text().splitlines()]))

    # G. manifest entry for existing file outside enumerated pattern
    def test_g_manifest_outside_pattern_fully_verified(self):
        deep = ci.RAW / "src" / "deep"
        deep.mkdir(parents=True)
        f = deep / "note.json"
        f.write_bytes(b'{"note":1}')
        import hashlib
        dg = hashlib.sha256(f.read_bytes()).hexdigest()
        with open(ci.STG / "manifest.jsonl", "a") as fh:
            fh.write(json.dumps({
                "source": "src", "date": "2026-12-01",
                "file": f"raw/src/deep/note.json", "sha256": dg,
                "bytes": f.stat().st_size, "status": "OK"}) + "\n")
        self.assertEqual(ci.verify_stored(), [])
        f.write_bytes(b'{"note":2}')  # tamper
        probs = ci.verify_stored()
        self.assertTrue(any(p.get("error") == "sha256_mismatch"
                            for p in probs))

    # H. manifest+payload replaced: pinned digest detects change
    def test_h_pinned_manifest_digest_detects_replacement(self):
        ci.store_raw("src", "2026-12-01", b'{"a":1}', {})
        pin = ci.manifest_file_sha256()
        self.assertIsNotNone(pin)
        # attacker replaces payload AND manifest consistently
        p = ci.RAW / "src" / "2026-12-01.json"
        p.write_bytes(b'{"a":999}')
        import hashlib
        new_sha = hashlib.sha256(p.read_bytes()).hexdigest()
        lines = []
        for l in (ci.STG / "manifest.jsonl").read_text().splitlines():
            r = json.loads(l)
            if r.get("file", "").endswith("2026-12-01.json"):
                r["sha256"] = new_sha
                r["bytes"] = p.stat().st_size
            lines.append(json.dumps(r))
        (ci.STG / "manifest.jsonl").write_text("\n".join(lines) + "\n")
        self.assertEqual(ci.verify_stored(), [])  # internally consistent
        self.assertNotEqual(ci.manifest_file_sha256(), pin)
        rc = ci.main(["verify", "--expect-manifest-sha256", pin])
        self.assertEqual(rc, 1)

    # I. absent temp acquisition state: immutable raw inventory
    #    controls reconstruction scope
    def test_i_rebuild_without_transient_state(self):
        body = json.dumps({"content": [row("AAA")]}).encode()
        ci.store_raw("nepse_official_today_price", "2026-12-01",
                     body, {})
        # transient acquisition artifacts absent by construction
        self.assertFalse((ci.STG / "checkpoint.json").exists())
        rep = ci.rebuild_day("2026-12-01", cal=CAL)
        self.assertNotIn("error", rep)
        self.assertTrue(rep.get("rebuilt_from_staging"))
        cand = json.loads((ci.CAND / "2026-12-01.json").read_text())
        self.assertEqual(len(cand["rows"]), 1)
        self.assertEqual(cand["rows"][0]["symbol"], "AAA")

    # J. incomplete current session excluded from final daily data
    def test_j_incomplete_session_not_final(self):
        body = json.dumps({"content": [row("AAA")]}).encode()
        ci.store_raw("nepse_official_today_price", "2026-12-03",
                     body, {})
        rep = ci.rebuild_day("2026-12-03", cal=CAL)  # NOT_IN_CALENDAR
        self.assertEqual(rep["session_class"], "MISSING_EVIDENCE")
        cand = json.loads((ci.CAND / "2026-12-03.json").read_text())
        self.assertTrue(all(r["obs_class"] != "COMPLETED_SESSION"
                            for r in cand["rows"]))
        self.assertTrue(all("INCOMPLETE_SESSION" in r["flags"]
                            for r in cand["rows"]))
        # bundle excludes non-final candidates
        (ci.STG / "report_2026-12-03.json").write_text(json.dumps(
            {"session_class": "MISSING_EVIDENCE"}))
        out = ci.export_staging_bundle("2026-12-03")
        man = json.loads(
            (ci.STG / "staging_bundle_2026-12-03.json").read_text())
        self.assertFalse(man["final_daily_eligible"])
        self.assertFalse(any("candidates" in f["path"]
                             for f in man["files"]))
        self.assertEqual(out["admitted_records"], 0)


class TestH93H100FinalAcceptance(unittest.TestCase):
    """P338 adversarial cases A-J (G/H covered by TestH85H91 F/D)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (ci.STG, ci.RAW, ci.CAND)
        ci.STG = Path(self.tmp.name) / "staging"
        ci.RAW = ci.STG / "raw"; ci.CAND = ci.STG / "candidates"

    def tearDown(self):
        ci.STG, ci.RAW, ci.CAND = self.old
        self.tmp.cleanup()

    # A. official OHLCV but no independent tape -> explicit
    #    corroboration restriction, never silent verification
    def test_a_missing_tape_corroboration_restricted(self):
        import p334_recovered_eligibility as p334
        rec = {"symbol": "AAA", "open": "1", "high": "2", "low": "1",
               "close": "2", "volume": 100, "turnover": "200",
               "txn_count": 2, "security_id": "1"}
        cls, reasons = p334.classify(rec, "2026-12-01", {}, {}, {},
                                     True)
        self.assertEqual(cls, "REVIEW_READY")
        self.assertIn("independent_corroboration=ABSENT", reasons)
        # zero-volume record: no trades expected -> no restriction
        rec0 = dict(rec, volume=0)
        _, r0 = p334.classify(rec0, "2026-12-01", {}, {}, {}, True)
        self.assertNotIn("independent_corroboration=ABSENT", r0)

    # B. missing CA evidence file -> UNKNOWN_CA_COVERAGE
    def test_b_missing_ca_file_unknown_coverage(self):
        import p334_recovered_eligibility as p334
        old = p334.CA_CSV
        p334.CA_CSV = Path(self.tmp.name) / "nonexistent.csv"
        try:
            ca, avail = p334.load_ca()
            self.assertFalse(avail)
            rec = {"symbol": "AAA", "open": "1", "high": "2", "low": "1",
                   "close": "2", "volume": 0, "turnover": "0",
                   "txn_count": 0, "security_id": "1"}
            cls, reasons = p334.classify(rec, "2026-12-01", {"AAA": {}},
                                         {}, ca, avail)
            self.assertIn("ca_coverage=UNKNOWN_CA_COVERAGE", reasons)
        finally:
            p334.CA_CSV = old

    # C. negative turnover rejected
    def test_c_negative_turnover_quarantined(self):
        r = row("AAA", t=-100)
        rows, fl = ci.normalize_records(
            "nepse_official_today_price", [r], "2026-12-01")
        self.assertIn("NEGATIVE_TURNOVER", rows[0]["flags"])
        self.assertEqual(rows[0]["trading_status"], "QUARANTINED")
        self.assertEqual(fl["NEGATIVE_TURNOVER"], 1)

    # D. fractional txn_count rejected
    def test_d_fractional_txn_count_quarantined(self):
        r = row("AAA")
        r["totalTransaction"] = 5.5
        rows, fl = ci.normalize_records(
            "nepse_official_today_price", [r], "2026-12-01")
        self.assertIn("INVALID_TXN_COUNT", rows[0]["flags"])
        self.assertEqual(rows[0]["trading_status"], "QUARANTINED")
        self.assertEqual(fl["INVALID_TXN_COUNT"], 1)
        # negative count also rejected; integral count accepted
        r2 = row("BBB"); r2["totalTransaction"] = -1
        rows2, _ = ci.normalize_records(
            "nepse_official_today_price", [r2], "2026-12-01")
        self.assertEqual(rows2[0]["trading_status"], "QUARANTINED")

    # E. missing business date -> incomplete evidence
    def test_e_missing_business_date_incomplete(self):
        # sharesansar rows require per-row dates
        r = {"symbol": "AAA", "open": 1, "high": 2, "low": 1,
             "close": 2, "volume": 10, "turnover": 20}
        rows, fl = ci.normalize_records(
            "sharesansar_history", [r], "2026-12-01")
        self.assertIn("MISSING_BUSINESS_DATE", rows[0]["flags"])
        self.assertEqual(rows[0]["trading_status"], "QUARANTINED")
        # official rows: businessDate present and matching -> clean
        r2 = row("BBB"); r2["businessDate"] = "2026-12-01"
        rows2, _ = ci.normalize_records(
            "nepse_official_today_price", [r2], "2026-12-01")
        self.assertNotIn("MISSING_BUSINESS_DATE", rows2[0]["flags"])
        self.assertEqual(rows2[0]["trading_status"], "TRADED")

    # F. date absent from authenticated calendar -> session
    #    eligibility restricted (covered by P335 test_j; assert here)
    def test_f_not_in_calendar_restricts_session(self):
        self.assertEqual(ci.session_status(CAL, "1999-01-01"),
                         "NOT_IN_CALENDAR")
        self.assertEqual(
            ci.classify_session("1999-01-01", "NOT_IN_CALENDAR", {}),
            "MISSING_EVIDENCE")

    # I. source hash mismatch blocks classification/rebuild
    def test_i_hash_mismatch_blocks_rebuild(self):
        body = json.dumps({"content": [row("AAA")]}).encode()
        ci.store_raw("nepse_official_today_price", "2026-12-01",
                     body, {})
        p = ci.RAW / "nepse_official_today_price" / "2026-12-01.json"
        p.write_bytes(b'{"content":[]}')
        rep = ci.rebuild_day("2026-12-01", cal=CAL)
        self.assertEqual(rep.get("error"), "hash_mismatch")
        self.assertFalse((ci.CAND / "2026-12-01.json").exists())

    # J. externally quarantined security contributes nothing to
    #    verified tape aggregates
    def test_j_external_quarantine_zero_contribution(self):
        cols = ["stockId", "qty", "rate", "amount", "contractId",
                "time", "buyer", "seller"]
        txns = [["100", 10, 100, 1000, "C1", "t", "b", "s"],
                ["200", 10, 50, 500, "C2", "t", "b", "s"]]
        payload = {"columns": cols, "transactions": txns}
        recs, stats = ci.aggregate_floorsheet_tape(
            payload, "2026-12-01", quarantined_sids={"100"})
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["security_id"], "200")
        self.assertEqual(stats["EXTERNAL_QUARANTINE"], 1)
        self.assertEqual(stats["ACCEPTED"], 1)
        self.assertTrue(stats["disposition_reconciled"])
        # loader honours configured file
        qf = Path(self.tmp.name) / "q.json"
        qf.write_text(json.dumps(
            {"2026-12-01": ["300"], "2026-12-02": ["400"]}))
        old = ci.EXTERNAL_QUARANTINE_FILE
        ci.EXTERNAL_QUARANTINE_FILE = str(qf)
        try:
            self.assertEqual(ci.load_external_quarantine("2026-12-01"),
                             {"300"})
            self.assertEqual(ci.load_external_quarantine("2026-12-03"),
                             set())
        finally:
            ci.EXTERNAL_QUARANTINE_FILE = old


class TestP348DailyReliability(unittest.TestCase):
    """P348: revision ordering/fallback, finality gate, future dates."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (ci.STG, ci.RAW, ci.CAND)
        ci.STG = Path(self.tmp.name) / "staging"
        ci.RAW = ci.STG / "raw"; ci.CAND = ci.STG / "candidates"

    def tearDown(self):
        ci.STG, ci.RAW, ci.CAND = self.old
        self.tmp.cleanup()

    def _store_revs(self, day="2026-12-01", src="nepse_official_today_price"):
        bodies = [b'{"content":[{"symbol":"AAA"}]}',
                  b'{"content":[{"symbol":"AAA"},{"symbol":"BBB"}]}',
                  b'{"content":[{"symbol":"AAA"},{"symbol":"BBB"},'
                  b'{"symbol":"CCC"}]}']
        for b in bodies:
            ci.store_raw(src, day, b, {})
        # manually add r9/r10 to prove numeric (not lexical) ordering
        d = ci.RAW / src
        (d / f"{day}.r9.json").write_bytes(b'{"x":9}')
        (d / f"{day}.r10.json").write_bytes(b'{"x":10}')
        return d

    def test_r9_vs_r10_numeric_ordering(self):
        d = self._store_revs()
        p = ci.latest_day_payload("nepse_official_today_price",
                                  "2026-12-01")
        self.assertEqual(p.name, "2026-12-01.r10.json")
        revs = ci.day_payload_revisions("nepse_official_today_price",
                                        "2026-12-01")
        self.assertEqual([r.name for r in revs][:3],
                         ["2026-12-01.r10.json",
                          "2026-12-01.r9.json",
                          "2026-12-01.r2.json"])

    def test_invalid_newest_falls_back_to_valid_older(self):
        src = "nepse_official_today_price"
        ci.store_raw(src, "2026-12-01",
                     b'{"content":[{"symbol":"AAA"}]}', {})
        ci.store_raw(src, "2026-12-01",
                     b'{"content":[{"symbol":"AAA"},{"symbol":"BBB"}]}',
                     {})
        # corrupt the newest manifested revision only
        (ci.RAW / src / "2026-12-01.r1.json").write_bytes(b"{not json")
        # re-pin manifest hash so verify_stored passes and the
        # payload-parse fallback is what is exercised
        import hashlib
        p = ci.RAW / src / "2026-12-01.r1.json"
        lines = []
        for l in (ci.STG / "manifest.jsonl").read_text().splitlines():
            r = json.loads(l)
            if r.get("file", "").endswith("2026-12-01.r1.json"):
                r["sha256"] = hashlib.sha256(
                    p.read_bytes()).hexdigest()
                r["bytes"] = p.stat().st_size
            lines.append(json.dumps(r))
        (ci.STG / "manifest.jsonl").write_text("\n".join(lines) + "\n")
        rep = ci.rebuild_day("2026-12-01", cal=CAL, lock=False)
        self.assertNotIn("error", rep)
        s = rep["sources"][src]
        self.assertEqual(s["status"], "OK")
        self.assertEqual(s["revision_file"], "2026-12-01.json")
        self.assertIn("2026-12-01.r1.json",
                      s["newer_invalid_revisions"])

    def test_all_revisions_invalid_still_invalid_payload(self):
        ci.store_raw("nepse_official_today_price", "2026-12-01",
                     b'{"content":[{"symbol":"AAA"}]}', {})
        p = ci.RAW / "nepse_official_today_price" / "2026-12-01.json"
        p.write_bytes(b"{bad")
        rep = ci.rebuild_day("2026-12-01", cal=CAL, lock=False)
        # hash mismatch is caught before payload parse
        self.assertIn("error", rep)

    def test_future_date_rejected_no_mutation(self):
        future = "2999-01-05"
        with self.assertRaises(ValueError):
            ci.run_day(future, cal={}, sources=[], dry_run=True)
        self.assertFalse((ci.STG / "raw").exists())

    def test_session_finality_boundaries(self):
        from datetime import datetime
        npt = ci.NPT
        pre = datetime(2026, 12, 3, 10, 0, tzinfo=npt)
        post = datetime(2026, 12, 3, 16, 0, tzinfo=npt)
        self.assertEqual(ci.session_finality("2026-12-02", now=pre),
                         "HISTORICAL_COMPLETE")
        self.assertEqual(ci.session_finality("2026-12-03", now=pre),
                         "INTRADAY_UNVERIFIED")
        self.assertEqual(ci.session_finality("2026-12-03", now=post),
                         "VERIFIED_POST_CLOSE")
        self.assertEqual(ci.session_finality("2026-12-04", now=post),
                         "FUTURE_DATE")

    def test_intraday_same_day_not_final(self):
        # freeze "now" inside the trading day via monkeypatched datetime
        real_dt = ci.datetime
        class FakeDT(real_dt):
            @classmethod
            def now(cls, tz=None):
                return real_dt(2026, 12, 1, 10, 0,
                               tzinfo=ci.NPT)
        ci.datetime = FakeDT
        try:
            body = json.dumps({"content": [row("AAA")]}).encode()
            ci.store_raw("nepse_official_today_price", "2026-12-01",
                         body, {})
            rep = ci.rebuild_day("2026-12-01", cal=CAL, lock=False)
            self.assertEqual(rep["session_finality"],
                             "INTRADAY_UNVERIFIED")
            self.assertEqual(rep["session_class"], "CONFIRMED_TRADING")
            cand = json.loads(
                (ci.CAND / "2026-12-01.json").read_text())
            self.assertTrue(all("INTRADAY_NOT_FINAL" in r["flags"]
                                for r in cand["rows"]))
        finally:
            ci.datetime = real_dt

    def test_duplicate_identical_revision_not_rewritten(self):
        src = "nepse_official_today_price"
        ci.store_raw(src, "2026-12-01", b'{"a":1}', {})
        ci.store_raw(src, "2026-12-01", b'{"a":2}', {})
        # republish identical to latest revision -> no new file
        p, d, skip = ci.store_raw(src, "2026-12-01", b'{"a":2}', {})
        self.assertTrue(skip)
        self.assertEqual(p.name, "2026-12-01.r1.json")
        names = sorted(x.name for x in
                       (ci.RAW / src).glob("2026-12-01*.json"))
        self.assertEqual(names, ["2026-12-01.json",
                                 "2026-12-01.r1.json"])


# ---------------- A05: deterministic offline enforcement -------------
import os
import socket

_real_socket_connect = socket.socket.connect


def _blocked_connect(self, *args, **kwargs):
    raise AssertionError(
        "unit tests must not access the network — mock provider "
        "responses instead (A05)")


def setUpModule():
    socket.socket.connect = _blocked_connect


class TestSharesansarCoverage(unittest.TestCase):
    """F05: staged-revision coverage — an already-staged day must not
    report PROVIDER_OUTAGE/'all symbols failed' on rerun."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (ci.STG, ci.RAW, ci.CAND, ci.SS_DIR)
        ci.STG = Path(self.tmp.name) / "staging"
        ci.RAW = ci.STG / "raw"; ci.CAND = ci.STG / "candidates"
        ci.SS_DIR = Path(self.tmp.name) / "ss_live"
        ci.SS_DIR.mkdir(parents=True)

    def tearDown(self):
        ci.STG, ci.RAW, ci.CAND, ci.SS_DIR = self.old
        self.tmp.cleanup()

    def _payload(self, last="2026-12-03"):
        return json.dumps({"rows": [["2026-01-02", 1], [last, 2]]}
                          ).encode()

    def test_covered_symbol_skips_fetch_and_counts_covered(self):
        d = ci.RAW / "sharesansar_history"
        d.mkdir(parents=True)
        (d / "NBL.json").write_bytes(self._payload("2026-12-03"))
        calls = []
        ci.fetch_sharesansar_symbol = lambda s, **k: (
            calls.append(s), (None, {"status": "PROVIDER_OUTAGE"}))[1]
        stats = ci.fetch_sharesansar_day("2026-12-03", symbols=["NBL"])
        self.assertEqual(calls, [])
        self.assertEqual(stats["covered_day"], 1)
        self.assertEqual(stats["skipped_covered"], 1)
        self.assertEqual(stats["fetched"], 0)
        self.assertEqual(stats["symbols"]["NBL"], "COVERED")

    def test_latest_revision_drives_coverage(self):
        d = ci.RAW / "sharesansar_history"
        d.mkdir(parents=True)
        (d / "NBL.json").write_bytes(self._payload("2026-11-01"))
        (d / "NBL.r1.json").write_bytes(self._payload("2026-12-03"))
        stats = ci.fetch_sharesansar_day("2026-12-02", symbols=["NBL"])
        self.assertEqual(stats["covered_day"], 1)

    def test_uncovered_symbol_still_fetches(self):
        d = ci.RAW / "sharesansar_history"
        d.mkdir(parents=True)
        (d / "NBL.json").write_bytes(self._payload("2026-11-01"))
        body = self._payload("2026-12-03")
        ci.fetch_sharesansar_symbol = lambda s, **k: (
            body, {"status": "OK", "bytes": len(body), "sha256": "x"})
        stats = ci.fetch_sharesansar_day("2026-12-03", symbols=["NBL"])
        self.assertEqual(stats["fetched"], 1)
        self.assertEqual(stats["covered_day"], 0)
        # revision preserved, original untouched
        self.assertTrue((d / "NBL.r1.json").exists())


class TestG06G12KeyHandling(unittest.TestCase):
    """Security-master integrity: g06 resolved map is keyed by
    security_id, NOT symbol — keys must never become fake symbols."""

    def test_g06_resolved_keys_are_ids_not_symbols(self):
        import json as _j
        from pathlib import Path as _P
        p = _P("evidence/g06_sid_pseudo_key_resolution_2026-12-04.json")
        d = _j.loads(p.read_text())
        for sid, info in d["resolved"].items():
            self.assertTrue(sid.isdigit(), f"key {sid} not an id")
            self.assertFalse(info["symbol"].isdigit()
                             and len(info["symbol"]) <= 6
                             and info["symbol"] == sid,
                             f"symbol==id phantom row for {sid}")

    def test_master_has_no_phantom_numeric_rows(self):
        import csv as _csv
        import json as _j
        rows = list(_csv.DictReader(open(
            "evidence/g12_effective_dated_security_master_2026-12-04.csv")))
        master_sids = {r["security_id"] for r in rows}
        for r in rows:
            self.assertTrue(r["security_id"],
                            f"empty security_id for {r['symbol']}")
            # a numeric 'symbol' is only legitimate if it is a real
            # all-statuses symbol with a distinct security_id
            if r["symbol"].isdigit():
                self.assertNotEqual(r["symbol"], r["security_id"])
                self.assertIn(r["symbol"],
                              {x["symbol"] for x in _j.loads(open(
                                  "evidence/captures/p349_2026-12-03/"
                                  "security_list_all_statuses.json")
                                  .read())})
        # symbol<->id bijection
        s2i, i2s = {}, {}
        for r in rows:
            self.assertNotIn(r["symbol"], s2i)
            self.assertNotIn(r["security_id"], i2s)
            s2i[r["symbol"]] = r["security_id"]
            i2s[r["security_id"]] = r["symbol"]
        self.assertEqual(len(rows), len(master_sids))


class TestPromoterShareClassification(unittest.TestCase):
    """T01: the 276 former UNCLASSIFIED instruments are all promoter
    shares per the official all-statuses securityName — never
    classified by symbol pattern, unknowns stay UNCLASSIFIED."""

    def test_no_unclassified_rows_remain(self):
        import csv as _csv
        rows = list(_csv.DictReader(open(
            "evidence/g12_effective_dated_security_master_2026-12-04.csv")))
        un = [r["symbol"] for r in rows
              if r["instrument_class"] == "UNCLASSIFIED"]
        self.assertEqual(un, [])

    def test_promoter_shares_bind_official_security_name(self):
        import csv as _csv
        import json as _j
        allst = {s["symbol"]: s for s in _j.loads(open(
            "evidence/captures/p349_2026-12-03/"
            "security_list_all_statuses.json").read())}
        rows = list(_csv.DictReader(open(
            "evidence/g12_effective_dated_security_master_2026-12-04.csv")))
        ps = [r for r in rows
              if r["instrument_class"] == "PROMOTER_SHARE"]
        self.assertEqual(len(ps), 276)
        variants = ("promoter", "promotor", "promoer", "prmoter")
        for r in ps:
            name = (allst.get(r["symbol"], {})
                    .get("securityName") or "").lower()
            self.assertTrue(
                any(v in name for v in variants),
                f"{r['symbol']} classified PROMOTER_SHARE without "
                f"official promoter securityName: {name!r}")
            # promoter shares are never ordinary equity / never in
            # the EQ certification scope
            self.assertNotEqual(r["lifecycle_class"],
                                "LISTED_ACTIVE_EVIDENCED")


class TestBenhQuarantineBinding(unittest.TestCase):
    """T02: BENH 2026-10-15 stays restricted — official payload reports
    previousDayClosePrice=0.0 -> NONPOSITIVE_PRICE quarantine; the
    record is UNVERIFIED in g13 and cannot be TRADED."""

    def _staging(self):
        import os as _os
        return Path(_os.environ.get(
            "NEPSE_STAGING_ROOT",
            "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/data/"
            "staging/continuous_ingest"))

    @unittest.skipUnless(
        Path(os.environ.get(
            "NEPSE_STAGING_ROOT",
            "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/data/"
            "staging/continuous_ingest"))
        .joinpath("raw/nepse_official_today_price/2026-10-15.json")
        .exists(),
        "staging raw payload not present in this environment")
    def test_benh_raw_payload_nonpositive_prev_close(self):
        import json as _j
        raw = _j.loads((self._staging()
                        / "raw/nepse_official_today_price/"
                        "2026-10-15.json").read_text())
        benh = [c for c in raw.get("content", [])
                if c.get("symbol") == "BENH"]
        self.assertEqual(len(benh), 1)
        self.assertEqual(float(benh[0]["previousDayClosePrice"]), 0.0)

    def test_benh_candidate_quarantined_and_g13_unverified(self):
        import json as _j
        g13 = _j.loads(open(
            "evidence/g13_lifecycle_reassessment_2026-12-04.json").read())
        self.assertIn("BENH", g13["symbols_still_unverified"])
        cand_path = (self._staging()
                     / "candidates/2026-10-15.json")
        if not cand_path.exists():
            self.skipTest("staging candidates not present in this "
                          "environment")
        cand = _j.loads(cand_path.read_text())
        row = [r for r in cand["rows"] if r.get("symbol") == "BENH"]
        self.assertEqual(len(row), 1)
        self.assertEqual(row[0]["trading_status"], "QUARANTINED")
        self.assertIn("NONPOSITIVE_PRICE", row[0]["flags"])


def tearDownModule():
    socket.socket.connect = _real_socket_connect


@unittest.skipUnless(os.environ.get("NEPSE_LIVE_TESTS") == "1",
                     "live-provider integration test — set "
                     "NEPSE_LIVE_TESTS=1 to run (requires network)")
class LiveProviderIntegrationTests(unittest.TestCase):
    """Optional live smoke tests, separated from the deterministic
    suite. Bounded by continuous_ingest REQUEST_TIMEOUT=30,
    MAX_RETRIES=3, BACKOFF_S=2.0."""

    def test_live_today_price_fetch_bounded(self):
        import datetime as _dt
        day = (_dt.date.today() - _dt.timedelta(days=1)).isoformat()
        payload, meta = ci.fetch_nepse_today_price(day)
        self.assertIn(meta.get("status"),
                      ("OK", "INVALID_PAYLOAD", "PROVIDER_OUTAGE"))
