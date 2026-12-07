import tempfile
import unittest
from pathlib import Path

from tools.reconcile_p444_successor import HOLD, reconcile, run


def pair(previous=2, current=3, start="2025-01-01", end="2025-01-02"):
    return {
        "pair_id": f"source.csv#{previous}->{current}",
        "source_path": "source.csv", "source_blob_sha": "a" * 40,
        "symbol": "ABCD", "previous_source_row": str(previous),
        "current_source_row": str(current), "previous_date": start, "current_date": end,
        "disposition": HOLD, "promotion_allowed": "false", "source_pair_tuple_equal": "true",
        "identity_scope": "current_snapshot_only", "historical_stable_id": "",
        "current_snapshot_security_id": "1",
        "previous_session_status": "UNKNOWN", "current_session_status": "UNKNOWN",
        "previous_market_sources": "", "current_market_sources": "",
    }


def master(start="2025-01-02", sid="1"):
    return {"symbol": "ABCD", "security_id": sid, "effective_from": start,
            "effective_to": "", "instrument_class": "EQUITY"}


class SuccessorTests(unittest.TestCase):
    def test_original_pairs_and_source_provenance_are_preserved(self):
        original = [pair(), pair(3, 4, "2025-01-02", "2025-01-03")]
        endpoints, pairs = reconcile(original, [master()], [], [], expected=(3, 2))
        for source, result in zip(original, pairs):
            self.assertEqual({k: result[k] for k in source}, source)
        self.assertEqual(pairs[0]["current_endpoint_id"], pairs[1]["previous_endpoint_id"])
        self.assertEqual(endpoints[0]["identity_review"], "OUTSIDE_OR_UNDEFINED_VALIDITY")
        self.assertEqual(endpoints[1]["identity_review"], "EXISTING_INTERVAL_MATCH_REVIEW")
        self.assertTrue(all(r["admitted_records"] == 0 for r in endpoints + pairs))

    def test_ambiguous_identity_and_conflicting_calendar_stay_held(self):
        closed = {"date": "2025-01-02", "status": "verified_closed", "scope": "all_securities",
                  "source_id": "exchange", "evidence_uri": "fixture", "source_record": "1"}
        opened = dict(closed, status="verified_open_observed", scope="security_only")
        endpoints, _ = reconcile([pair()], [master(), master(sid="2")], [],
                                 [closed, opened], expected=(2, 1))
        self.assertEqual(endpoints[1]["identity_review"], "AMBIGUOUS_OR_OVERLAPPING_INTERVAL")
        self.assertEqual(endpoints[1]["calendar_review"], "CONFLICTING_OPEN_AND_CLOSED_EVIDENCE")
        self.assertEqual(endpoints[1]["disposition"], HOLD)

    def test_listing_and_observation_do_not_prove_execution(self):
        hint = {"symbol": "ABCD", "security_id": "1", "verified_first_execution_eligible": "True",
                "independently_established_first_executed_trade_date": "",
                "earliest_observed_positive_volume_date": "2025-01-02"}
        endpoints, _ = reconcile([pair()], [master()], [hint], [], expected=(2, 1))
        self.assertEqual(endpoints[1]["p131_date_matched_evidence"], "[]")

    def test_duplicate_and_conflicting_sources_fail_closed(self):
        one = pair()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            reconcile([one, dict(one)], [], [], [], expected=(2, 2))
        inconsistent = dict(pair(3, 4, "2025-01-02", "2025-01-03"), source_blob_sha="b" * 40)
        with self.assertRaisesRegex(ValueError, "Conflicting endpoint provenance"):
            reconcile([one, inconsistent], [], [], [], expected=(3, 2))
        with self.assertRaisesRegex(ValueError, "Unexpected endpoint/pair counts"):
            reconcile([one], [], [], [], expected=(3, 1))

    def test_tampered_input_and_existing_output_are_refused(self):
        with tempfile.TemporaryDirectory() as parent:
            root = Path(parent)
            matrix = root / "matrix.csv"
            matrix.write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch: matrix"):
                run(matrix, matrix, root / "new")
            self.assertFalse((root / "new").exists())
            existing = root / "existing"
            existing.mkdir()
            marker = existing / "preserve"
            marker.write_text("unchanged")
            with self.assertRaises(FileExistsError):
                run(matrix, matrix, existing)
            self.assertEqual(marker.read_text(), "unchanged")
