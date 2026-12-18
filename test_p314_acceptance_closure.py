"""P314 regression tests: acceptance-closure interfaces, not counts."""
import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"
sys.path.insert(0, str(ROOT / "tools"))
import p314_acceptance_closure as p314  # noqa: E402

STAMP = "2026-12-01"
REQ = EV / f"p314_acceptance_requests_{STAMP}.json"
MAN = EV / f"p314_acceptance_manifest_{STAMP}.json"
FIELDS = ["open", "high", "low", "close", "volume", "turnover", "txn_count"]


class TestP314Loaders(unittest.TestCase):
    """T04/T06: conflicting duplicates and missing provenance rejected."""

    def test_conflicting_duplicate_request_rejected(self):
        # _put: identical dup ok, conflicting dup rejected
        store = {}
        p314._put(store, "k", {"a": 1}, "src")
        p314._put(store, "k", {"a": 1}, "src")
        with self.assertRaises(p314.DuplicateConflict):
            p314._put(store, "k", {"a": 2}, "src")
        # loader-level: conflicting gap_id across batch files rejected
        with tempfile.TemporaryDirectory() as td:
            ev = Path(td)
            for i, val in enumerate(("1", "2")):
                (ev / f"p312_admission_requests_v2_batch_{i:02d}_"
                       f"{STAMP}.json").write_text(json.dumps(
                    {"requests": [{"gap_id": "G1",
                                   "corrected_fields": {"close": val}}]}))
            old = p314.EV
            try:
                p314.EV = ev
                with self.assertRaises(p314.DuplicateConflict):
                    p314.load_p312_requests()
            finally:
                p314.EV = old

    def test_agent6_loader_rejects_missing_provenance(self):
        header = ",".join(p314.A6_REQUIRED_COLS)
        good = {c: "x" for c in p314.A6_REQUIRED_COLS}
        good.update({"gap_id": "G", "field": "turnover",
                     "candidate_value": "1", "match_kind": "EXACT"})
        row = ",".join(str(good[c]) for c in p314.A6_REQUIRED_COLS)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "cand.csv"
            old = p314.A6_CANDIDATES
            try:
                p314.A6_CANDIDATES = p
                # row missing source_sha256 -> provenance rejection
                bad = dict(good); bad["source_sha256"] = ""
                p.write_text(header + "\n" + ",".join(
                    str(bad[c]) for c in p314.A6_REQUIRED_COLS) + "\n")
                with self.assertRaises(ValueError) as cm:
                    p314.load_agent6_candidates()
                self.assertIn("missing provenance", str(cm.exception))
                self.assertIn("source_sha256", str(cm.exception))
                # fully-provenanced row passes provenance, fails coverage
                p.write_text(header + "\n" + row + "\n")
                with self.assertRaises(ValueError) as cm:
                    p314.load_agent6_candidates()
                self.assertIn("expected 291", str(cm.exception))
            finally:
                p314.A6_CANDIDATES = old


class TestP314Package(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(REQ.read_text())
        cls.reqs = {r["gap_id"]: r for r in cls.doc["requests"]}
        cls.man = json.loads(MAN.read_text())

    def test_exact_gap_coverage(self):
        self.assertEqual(len(self.doc["requests"]), 1352)
        self.assertEqual(len(self.reqs), 1352)
        self.assertTrue(all(g.startswith("P266-OHV-") for g in self.reqs))

    def test_all_291_candidates_pending_none_promoted(self):
        pending = [c for r in self.reqs.values()
                   for c in r["pending_dependency_candidates"].values()]
        self.assertEqual(len(pending), 291)
        closes = [c for c in pending if c["field"] == "close"]
        turns = [c for c in pending if c["field"] == "turnover"]
        self.assertEqual(len(closes), 172)
        self.assertEqual(len(turns), 119)
        for c in closes:
            self.assertEqual(c["dependency_state"],
                             "HOLD_CHRONOLOGY_AND_CLOSE_SEMANTICS")
        for c in turns:
            self.assertEqual(c["dependency_state"],
                             "HOLD_DEDUP_AND_ROUNDING_VALIDATION")
        for r in self.reqs.values():
            self.assertEqual(r["promoted_candidate_fields"], {})
            for f in r["promoted_candidate_fields"]:
                self.assertNotIn(f, r["corrected_fields"])

    def test_pending_candidates_carry_full_provenance(self):
        for r in self.reqs.values():
            for c in r["pending_dependency_candidates"].values():
                for k in ("source_file", "source_sha256", "source_binding",
                          "verification_status", "requires",
                          "evidence_class", "dependency_state"):
                    self.assertTrue(c.get(k) not in (None, ""),
                                    f"{r['gap_id']} missing {k}")
                # match_kind is turnover-specific (EXACT/TOLERANCE)
                if c["field"] == "turnover":
                    self.assertTrue(c.get("match_kind"))

    def test_open_carry_only_on_two_records_with_evidence(self):
        withheld = [g for g, r in self.reqs.items() if r["open_withheld"]]
        self.assertEqual(set(withheld), {"P266-OHV-2016-09-25-JSLBB",
                                       "P266-OHV-2016-09-25-NGPL"})
        for g in withheld:
            r = self.reqs[g]
            det = r["open_withheld_detail"]["open_carry_check"]
            self.assertEqual(det["status"], "CHECKED")
            self.assertIn("prior_session_close", det)
            self.assertIn("same_date_prevalence", det)
            # open withheld -> not corrected, not pending-promoted
            self.assertNotIn("open", r["corrected_fields"])
            self.assertIn("open", r["unresolved_fields"])
        # no other record carries the contested-semantics marker
        for g, r in self.reqs.items():
            if g not in withheld:
                self.assertIsNone(r["open_withheld_detail"])

    def test_requests_bind_identity_gate_and_conflicts(self):
        for r in self.reqs.values():
            self.assertTrue(r["security_id"])
            gb = r["release_gate_binding"]
            self.assertEqual(gb["kind"], "p159_record_admission_pointer")
            self.assertEqual(gb["rule_version"], "p159.v1")
            self.assertTrue(gb["record_sha256"])
            # every request verifies under the production interface
            ok, reason = p314.verify_request_integrity(r)
            self.assertTrue(ok, f'{r["gap_id"]}: {reason}')

    def test_tampering_rejected(self):
        good = json.loads(json.dumps(next(iter(self.reqs.values()))))
        # altered gap_id breaks gate binding recompute? gap_id not in hash;
        # alter corrected value -> sha mismatch
        bad = json.loads(json.dumps(good))
        bad["corrected_fields"]["close"] = "1"
        ok, _ = p314.verify_request_integrity(bad)
        self.assertFalse(ok)
        # pending candidate promoted without acceptance -> reject
        bad = json.loads(json.dumps(good))
        bad["pending_dependency_candidates"] = {
            "close": {"field": "close", "candidate_value": "5",
                      "source_sha256": "x", "source_binding": "{}"}}
        bad["corrected_fields"]["close"] = "5"
        bad["unresolved_fields"] = [u for u in bad["unresolved_fields"]
                                    if u != "close"]
        # fix hashes so only the promotion rule fires
        bad["proposed_values_sha256"] = p314.sha256_obj(
            bad["corrected_fields"])
        ok, reason = p314.verify_request_integrity(bad)
        self.assertFalse(ok)
        self.assertIn("promoted_without_acceptance", reason)
        # stale methodology
        bad = json.loads(json.dumps(good))
        bad["methodology_version"] = "p313_consolidated_v1"
        ok, _ = p314.verify_request_integrity(bad)
        self.assertFalse(ok)
        # nonzero admission
        bad = json.loads(json.dumps(good))
        bad["admitted_records"] = 1
        ok, _ = p314.verify_request_integrity(bad)
        self.assertFalse(ok)
        # unresolved field smuggled into corrected
        bad = json.loads(json.dumps(good))
        bad["corrected_fields"]["txn_count"] = "9"
        bad["proposed_values_sha256"] = p314.sha256_obj(
            bad["corrected_fields"])
        ok, reason = p314.verify_request_integrity(bad)
        self.assertFalse(ok)
        self.assertIn("unresolved_field_in_corrected", reason)

    def test_partial_corrections_never_complete(self):
        for r in self.reqs.values():
            self.assertEqual(r["completeness"], "PARTIAL_FIELD_CORRECTION")
            self.assertTrue(r["atomic_record_update"])
            for f in r["unresolved_fields"]:
                self.assertNotIn(f, r["corrected_fields"])

    def test_manifest_categories(self):
        c = self.man["counts"]
        self.assertEqual(c["validated_complete_candles"], 0)
        self.assertEqual(c["pending_dependency_candidates"], 291)
        self.assertEqual(c["promoted_candidate_fields"], 0)
        self.assertEqual(c["approved_records"], 0)
        self.assertEqual(c["admitted_records"], 0)
        self.assertEqual(c["pending_close"], 172)
        self.assertEqual(c["pending_turnover"], 119)
        self.assertTrue(self.man["agent6_handoff"]["verified_against_files"])

    def test_agent6_package_hashes_match_manifest(self):
        import hashlib
        h = json.loads((EV / "agent6_final_handoff_v1.json").read_text())
        for name, key in (("agent6_correction_candidates_2026-12-01.csv",
                           "candidate_package_sha256"),
                          ("agent6_unresolved_field_recovery_2026-12-01.csv",
                           "evidence_package_sha256")):
            actual = hashlib.sha256((EV / name).read_bytes()).hexdigest()
            self.assertEqual(actual, h[key])
            self.assertEqual(self.man["agent6_handoff"][key], h[key])


if __name__ == "__main__":
    unittest.main()
