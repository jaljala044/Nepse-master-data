"""Agent 11 — independent adversarial acceptance for P322 ingestion.

Runs against tools/continuous_ingest.py @ a9b92220 (PR #55 head).
Cases A-J from the addendum, hardened per continuation TASK 01:
strict exception types, resolved-path containment, symlink/traversal/
sibling-prefix escapes, zero-unauthorized-write checks, per-transaction
disposition evidence via single-row fixtures, nonempty mocked dry-run.
NEPSE_STAGING_ROOT is rebound to a temp dir; nothing real is touched.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import continuous_ingest as ci  # noqa: E402

COLS = ["stockId", "qty", "rate", "amount", "contractId",
        "time", "buyer", "seller"]


def tape_payload(rows):
    return {"columns": list(COLS), "transactions": rows}


def txn(sid="100", qty="10", rate="100", amt="1000", cid="C1",
        t="10:00:00", buyer="B1", seller="S1"):
    return [sid, qty, rate, amt, cid, t, buyer, seller]


def tree_files(root):
    return {str(p.relative_to(root)) for p in Path(root).rglob("*")
            if p.is_file()}


class StagingSandbox:
    """Context manager rebinding ci.STG/RAW/CAND to a temp dir."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()

    def __enter__(self):
        self.root = Path(self.tmp.name)
        self._old = (ci.STG, ci.RAW, ci.CAND)
        ci.STG = self.root
        ci.RAW = self.root / "raw"
        ci.CAND = self.root / "candidates"
        return self

    def __exit__(self, *a):
        ci.STG, ci.RAW, ci.CAND = self._old
        self.tmp.cleanup()


class PathSecurityTests(unittest.TestCase):
    """A/B: manifest path escapes — expected: rejection or containment.

    D-P322-01: store_raw performs NO validation of source/day path
    components. These tests assert the REQUIRED behavior and currently
    FAIL, reproducing the defect.
    """

    def test_dotdot_source_rejected_or_contained(self):
        with StagingSandbox() as sb:
            before = tree_files(sb.root)
            try:
                p, _, _ = ci.store_raw("../escape", "2026-12-02",
                                       b"{}", {"src": "t"})
            except (ValueError, TypeError):
                return  # strict rejection: acceptable
            resolved = Path(p).resolve()
            self.assertTrue(
                str(resolved).startswith(str((sb.root / "raw").resolve())),
                f"path escaped raw root: {resolved}")
            # zero unauthorized writes outside raw/
            new = tree_files(sb.root) - before
            for rel in new:
                self.assertTrue(
                    rel.startswith("raw" + os.sep),
                    f"unauthorized write: {rel}")

    def test_nested_dotdot_source_rejected(self):
        with StagingSandbox():
            with self.assertRaises((ValueError, TypeError)):
                ci.store_raw("a/../../b", "2026-12-02", b"{}", {})

    def test_dotdot_day_rejected_or_contained(self):
        with StagingSandbox() as sb:
            try:
                p, _, _ = ci.store_raw("src", "../../x", b"{}", {})
            except (ValueError, TypeError):
                return
            resolved = Path(p).resolve()
            self.assertTrue(
                str(resolved).startswith(str((sb.root / "raw").resolve())),
                f"day traversal escaped: {resolved}")

    def test_symlink_source_dir_escape_contained(self):
        """A symlinked source dir pointing outside raw/ must not allow
        writes outside the authorized root."""
        with StagingSandbox() as sb:
            outside = sb.root.parent / f"{sb.root.name}_outside"
            outside.mkdir(exist_ok=True)
            try:
                link = sb.root / "raw" / "evil_link"
                sb.root.joinpath("raw").mkdir(parents=True,
                                              exist_ok=True)
                os.symlink(str(outside), str(link))
                try:
                    p, _, _ = ci.store_raw("evil_link", "2026-12-02",
                                           b"{}", {})
                except (ValueError, TypeError):
                    return  # rejection acceptable
                resolved = Path(p).resolve()
                self.assertFalse(
                    str(resolved).startswith(str(outside.resolve())),
                    f"write escaped via symlink: {resolved}")
            finally:
                import shutil
                shutil.rmtree(outside, ignore_errors=True)

    def test_absolute_source_rejected(self):
        with StagingSandbox():
            with self.assertRaises((ValueError, TypeError)):
                ci.store_raw("/tmp/abs", "2026-12-02", b"{}", {})


class TapeEligibilityTests(unittest.TestCase):
    """C-J: aggregation eligibility with per-transaction disposition
    evidence (single-row fixtures => each disposition is individual,
    not inferred from aggregate counters)."""

    # --- aggregation eligibility ---

    def test_c_missing_contract_id_restricted(self):
        payload = tape_payload([
            ["100", "10", "100", "1000", None, "10:00", "B", "S"]])
        recs, stats = ci.aggregate_floorsheet_tape(payload, "2026-12-02")
        self.assertEqual(stats.get("RESTRICTED_NO_CONTRACT_ID", 0), 1)
        self.assertEqual(stats["accepted_txns"], 0)
        self.assertEqual(recs, [])

    def test_f_non_numeric_amount_rejected(self):
        # dec() maps unparseable -> None -> INVALID_TXN_NONFINITE
        recs, stats = ci.aggregate_floorsheet_tape(
            tape_payload([txn(cid="C1", amt="abc")]), "2026-12-02")
        self.assertEqual(stats.get("INVALID_TXN_NONFINITE", 0), 1)
        self.assertEqual(stats["accepted_txns"], 0)

    def test_f_negative_amount_rejected(self):
        recs, stats = ci.aggregate_floorsheet_tape(
            tape_payload([txn(cid="C1", amt="-5")]), "2026-12-02")
        self.assertEqual(stats.get("INVALID_TXN_FIELD", 0), 1)
        self.assertEqual(stats["accepted_txns"], 0)

    def test_f_arithmetic_mismatch_rejected(self):
        recs, stats = ci.aggregate_floorsheet_tape(
            tape_payload([txn(cid="C1", qty="10", rate="100",
                              amt="999")]), "2026-12-02")
        self.assertEqual(stats.get("INVALID_TXN_ARITHMETIC", 0), 1)
        self.assertEqual(stats["accepted_txns"], 0)

    def test_f_subtolerance_rounding_restricted_not_accepted(self):
        recs, stats = ci.aggregate_floorsheet_tape(
            tape_payload([txn(cid="C1", qty="10", rate="100",
                              amt="1000.004")]), "2026-12-02")
        self.assertEqual(stats.get("RESTRICTED_ROUNDING_REVIEW", 0), 1)
        self.assertEqual(stats["accepted_txns"], 0)

    def test_f_zero_qty_excluded(self):
        recs, stats = ci.aggregate_floorsheet_tape(
            tape_payload([txn(cid="C1", qty="0", amt="0")]),
            "2026-12-02")
        self.assertEqual(stats.get("EXCLUDED_ZERO_QTY", 0), 1)
        self.assertEqual(stats["accepted_txns"], 0)

    def test_g_conflicting_duplicate_group_quarantined(self):
        payload = tape_payload([
            txn(cid="C1", rate="100", amt="1000"),
            txn(cid="C1", rate="101", amt="1010"),
            txn(cid="C2", rate="100", amt="1000")])
        recs, stats = ci.aggregate_floorsheet_tape(payload, "2026-12-02")
        self.assertEqual(stats["conflict_contracts"], 1)
        self.assertEqual(stats.get("CONFLICTING_DUPLICATE", 0), 2)
        self.assertEqual(stats["accepted_txns"], 1)
        self.assertEqual(float(recs[0]["volume"]), 10.0)

    def test_h_per_transaction_disposition_reconciles(self):
        payload = tape_payload([
            txn(cid="C1"), txn(cid="C1"),                    # identical dup
            txn(cid="C2", rate="101", amt="1010"),
            txn(cid="C2", rate="102", amt="1020"),           # conflict pair
            ["100", "10", "100", "1000", None, "t", "B", "S"],  # no cid
            ["100", "x", "100", "1000", "C9", "t", "B", "S"],  # bad qty
        ])
        recs, stats = ci.aggregate_floorsheet_tape(payload, "2026-12-02")
        self.assertTrue(stats["disposition_reconciled"])
        self.assertEqual(stats["input_transactions"], 6)
        disp_keys = [k for k in stats
                     if k not in ("symbols", "transactions",
                                  "accepted_txns", "conflict_contracts",
                                  "disposition_reconciled",
                                  "input_transactions")]
        self.assertEqual(sum(stats[k] for k in disp_keys), 6)
        # individual dispositions present
        self.assertEqual(stats.get("IDENTICAL_DUPLICATE", 0), 1)
        self.assertEqual(stats.get("CONFLICTING_DUPLICATE", 0), 2)
        self.assertEqual(stats.get("RESTRICTED_NO_CONTRACT_ID", 0), 1)
        self.assertGreaterEqual(stats.get("INVALID_TXN_NONFINITE", 0), 1)

    def test_h_malformed_row_disposition(self):
        payload = tape_payload([["100"]])  # too short
        recs, stats = ci.aggregate_floorsheet_tape(payload, "2026-12-02")
        self.assertTrue(stats["disposition_reconciled"])
        self.assertEqual(stats["input_transactions"], 1)

    # --- chronology eligibility (PARTIAL scope) ---

    def test_d_malformed_time_does_not_crash_disposition(self):
        """PARTIAL: tape aggregation does not itself certify chronology;
        malformed time values must not corrupt the disposition ledger."""
        payload = tape_payload([
            txn(cid="C1", t="not-a-time"),
            txn(cid="C2", t="25:99:99")])
        recs, stats = ci.aggregate_floorsheet_tape(payload, "2026-12-02")
        self.assertTrue(stats["disposition_reconciled"])
        self.assertEqual(stats["input_transactions"], 2)

    # --- broker eligibility (PARTIAL scope) ---

    def test_e_missing_broker_identity_observation(self):
        """PARTIAL: aggregation does NOT gate on buyer/seller presence —
        broker eligibility is a downstream (Agent-5) concern. Documented
        observation: empty buyer/seller txns are ACCEPTED at tape level."""
        payload = tape_payload([
            txn(cid="C1", buyer="", seller=""),
            txn(cid="C2", buyer=None, seller=None)])
        recs, stats = ci.aggregate_floorsheet_tape(payload, "2026-12-02")
        # both have distinct contractIds and valid fields -> accepted at
        # aggregation layer; recorded as observation for broker layer
        self.assertEqual(stats["accepted_txns"], 2)

    # --- calendar ---

    def test_j_missing_calendar_never_confirmed_nontrading(self):
        cal = {"2026-12-01": ("verified_open", "")}
        self.assertEqual(ci.session_status(cal, "1999-01-01"),
                         "NOT_IN_CALENDAR")
        self.assertNotEqual(ci.session_status(cal, "1999-01-01"),
                            "CONFIRMED_NON_TRADING")


class DryRunPurityTests(unittest.TestCase):
    """I: dry-run with NONEMPTY mocked source responses must mutate
    nothing on the filesystem."""

    def _fake_today_price(self, day):
        records = [{"symbol": "NABIL", "trading_date": day,
                    "open": "100", "high": "110", "low": "90",
                    "close": "105", "volume": "1000",
                    "turnover": "105000", "txn_count": "5"}]
        body = json.dumps({"content": records}).encode()
        return ({"records": records, "raw_bytes": body,
                 "sha256": ci.sha256_bytes(body), "bytes": len(body),
                 "raw_rows": 1}, {"status": "OK"})

    def _fake_floorsheet(self, day):
        payload = tape_payload([txn(cid="C1")])
        body = json.dumps(payload).encode()
        recs, tst = ci.aggregate_floorsheet_tape(payload, day)
        return ({"records": recs, "raw_bytes": body,
                 "sha256": ci.sha256_bytes(body), "bytes": len(body),
                 "tape_transactions": tst["transactions"]},
                {"status": "OK", "sha256": ci.sha256_bytes(body),
                 "bytes": len(body)})

    def test_dry_run_nonempty_sources_zero_writes(self):
        with StagingSandbox() as sb:
            before = tree_files(sb.root)
            with mock.patch.object(ci, "fetch_nepse_today_price",
                                   side_effect=self._fake_today_price), \
                 mock.patch.object(ci, "fetch_yonepse_floorsheet",
                                   side_effect=self._fake_floorsheet):
                report = ci.run_day("2026-12-02", cal={},
                                    sources=["nepse_official_today_price",
                                             "yonepse_floorsheet"],
                                    dry_run=True)
            after = tree_files(sb.root)
            self.assertEqual(before, after,
                             f"dry-run mutated fs: {after - before}")
            # sources actually produced rows (non-vacuous test)
            self.assertGreater(report["sources"]
                               ["nepse_official_today_price"]["rows"], 0)
            self.assertTrue(report["dry_run"])

    def test_non_dry_run_writes_only_under_staging(self):
        """Sanity: a real run writes raw/, manifest, candidates — all
        inside STG."""
        with StagingSandbox() as sb:
            with mock.patch.object(ci, "fetch_nepse_today_price",
                                   side_effect=self._fake_today_price), \
                 mock.patch.object(ci, "fetch_yonepse_floorsheet",
                                   side_effect=self._fake_floorsheet):
                ci.run_day("2026-12-02", cal={},
                           sources=["nepse_official_today_price",
                                    "yonepse_floorsheet"],
                           dry_run=False)
            for rel in tree_files(sb.root):
                self.assertTrue(
                    not rel.startswith("..") and
                    (sb.root / rel).resolve().is_relative_to(
                        sb.root.resolve()),
                    f"write outside staging root: {rel}")


if __name__ == "__main__":
    unittest.main()
