"""P313 regression tests: consolidated correction package integrations."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"
sys.path.insert(0, str(ROOT / "tools"))
import p313_consolidation as p313  # noqa: E402

STAMP = "2026-12-01"
REQ = EV / f"p313_consolidated_requests_{STAMP}.json"
MAN = EV / f"p313_consolidation_manifest_{STAMP}.json"
FIELDS = ["open", "high", "low", "close", "volume", "turnover", "txn_count"]


class TestP313Consolidation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(REQ.read_text())
        cls.reqs = {r["gap_id"]: r for r in cls.doc["requests"]}
        cls.man = json.loads(MAN.read_text())

    def test_one_request_per_gap_no_duplicates(self):
        self.assertEqual(len(self.doc["requests"]), 1352)
        self.assertEqual(len(self.reqs), 1352)
        # P308/P309 14-gap staging subsumed, not duplicated
        self.assertIn("SUBSUMED", self.man["supersedes"]
                      ["p308_pr32_p14_consensus_gaps"])

    def test_agent6_adoption_counts(self):
        self.assertEqual(self.man["counts"]["agent6_close_adopted"], 172)
        self.assertEqual(self.man["counts"]["agent6_turnover_adopted"], 119)
        adopted_close = sum(1 for r in self.reqs.values()
                            if "close" in r.get("adopted_agent6_fields", {}))
        self.assertEqual(adopted_close, 172)

    def test_open_withheld_records_valid_without_open(self):
        withheld = [g for g, r in self.reqs.items() if r["open_withheld"]]
        self.assertEqual(set(withheld), {"P266-OHV-2016-09-25-JSLBB",
                                       "P266-OHV-2016-09-25-NGPL"})
        for g in withheld:
            r = self.reqs[g]
            self.assertNotIn("open", r["corrected_fields"])
            self.assertIn("open", r["unresolved_fields"])
            self.assertEqual(r["record_status"], "VALIDATED_PARTIAL_CORRECTION")
            self.assertEqual(r["validation"]["geometry"], "ok")
            self.assertIn("CONTESTED_SEMANTICS", json.dumps(
                r["adopted_agent6_fields"]["open_withheld"]))

    def test_partial_corrections_cannot_be_complete(self):
        for r in self.reqs.values():
            self.assertEqual(r["completeness"], "PARTIAL_FIELD_CORRECTION")
            self.assertTrue(r["atomic_record_update"])
            # unresolved fields never appear in corrected_fields
            for f in r["unresolved_fields"]:
                self.assertNotIn(f, r["corrected_fields"])

    def test_txn_count_optional_not_blocking(self):
        self.assertIn("OPTIONAL", self.man["txn_count_policy"])
        for r in self.reqs.values():
            if "txn_count" in r["unresolved_fields"]:
                self.assertIn("txn_count", r["optional_unavailable_fields"])

    def test_integrity_verification_rejects_tampering(self):
        good = next(iter(self.reqs.values()))
        ok, reason = p313.verify_request_integrity(good)
        self.assertTrue(ok, reason)
        # stale methodology
        bad = dict(good); bad["methodology_version"] = "p312"
        ok, reason = p313.verify_request_integrity(bad)
        self.assertFalse(ok)
        self.assertIn("stale", reason)
        # tampered values
        bad = json.loads(json.dumps(good))
        bad["corrected_fields"]["close"] = "999999"
        ok, reason = p313.verify_request_integrity(bad)
        self.assertFalse(ok)
        self.assertIn("sha256", reason)
        # nonzero admission
        bad = json.loads(json.dumps(good)); bad["admitted_records"] = 1
        ok, reason = p313.verify_request_integrity(bad)
        self.assertFalse(ok)

    def test_all_requests_fail_closed(self):
        for r in self.reqs.values():
            self.assertEqual(r["admitted_records"], 0)
            self.assertEqual(r["approval_contract"], "p150.approval.v1")
            self.assertEqual(r["methodology_version"],
                             "p313_consolidated_v1")
            self.assertTrue(r["proposed_values_sha256"])
            self.assertTrue(r["evidence_sha256"])
        self.assertEqual(self.doc["admitted_records"], 0)

    def test_agent7_not_consumed(self):
        self.assertIn("NOT_CONSUMED", self.man["agent7_pr36"])

    def test_candle_geometry_on_final_records(self):
        # every validated request must pass geometry on its final field set
        import p312_correction_integrity as p312  # noqa
        for r in list(self.reqs.values()):
            if r["record_status"] != "VALIDATED_PARTIAL_CORRECTION":
                continue
            ok, reason = p312.validate_candle(r["corrected_fields"])
            self.assertTrue(ok, f'{r["gap_id"]}: {reason}')


if __name__ == "__main__":
    unittest.main()
