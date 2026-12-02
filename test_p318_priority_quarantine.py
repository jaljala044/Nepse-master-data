"""P318 regression tests — priority quarantine closure artifacts."""
import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"


def j(name):
    return json.loads((EV / name).read_text())


class TestP318June26(unittest.TestCase):
    def test_session_coverage(self):
        d = j("p318_june26_decisions_2026-12-02.json")
        self.assertEqual(d["session"], "2026-06-26")
        self.assertEqual(d["symbols_evaluated"], 359)
        self.assertEqual(d["official_observations"], 359)
        self.assertEqual(d["sharesansar_observations"], 274)
        self.assertEqual(d["priority_95_tail_symbols"], 189)
        self.assertEqual(d["admitted_records"], 0)

    def test_decision_classes_cover_all(self):
        d = j("p318_june26_decisions_2026-12-02.json")
        self.assertEqual(sum(d["decision_class_counts"].values()), 359)
        self.assertEqual(sum(d["request_type_counts"].values()), 359)

    def test_tape_adjudication_present(self):
        d = j("p318_june26_decisions_2026-12-02.json")
        cc = d["decision_class_counts"]
        self.assertIn("TAPE_CONFIRMS_PUBLISHED", cc)
        self.assertIn("TAPE_REFUTES_PUBLISHED", cc)


class TestP318RootCause(unittest.TestCase):
    def test_counts_cover_records(self):
        d = j("p318_repeat_rootcause_2026-12-02.json")
        self.assertEqual(sum(d["root_cause_counts"].values()),
                         d["records"])
        self.assertEqual(d["records"], 38205)

    def test_root_causes_distinguish(self):
        d = j("p318_repeat_rootcause_2026-12-02.json")
        rc = d["root_cause_counts"]
        self.assertIn("GENUINE_REPEAT_OBSERVATION", rc)
        self.assertIn("STALE_VENDOR_CARRY", rc)
        self.assertTrue(set(rc) <= {
            "INVALID_PRICE_OR_EVIDENCE", "IDENTITY_OR_LIFECYCLE_BLOCK",
            "GENUINE_REPEAT_OBSERVATION", "STALE_VENDOR_CARRY",
            "REPEATED_LABEL_NO_TAPE_EVIDENCE", "INHERITED_GATE_ONLY"})
        # stale carry must be a minority — repeats are mostly genuine
        self.assertLess(rc["STALE_VENDOR_CARRY"],
                        rc["GENUINE_REPEAT_OBSERVATION"])

    def test_origin_documented(self):
        d = j("p318_repeat_rootcause_2026-12-02.json")
        self.assertIn("adjacent", d["origin"]["upstream_rule"])
        self.assertIn("repeated_adjacent_ohlcv_candidates",
                      d["origin"]["evidence_ref"])
        self.assertIn("CANDIDATE_REQUIRES_TRADE_EVIDENCE",
                      d["origin"]["upstream_rule"])


class TestP318W200(unittest.TestCase):
    def test_probe_accounting(self):
        d = j("p318_w200_targeted_probe_2026-12-02.json")
        self.assertEqual(d["pairs"], 411)
        ts = d["tape_state_counts"]
        self.assertEqual(sum(ts.values()), 411)
        self.assertEqual(d["admitted_records"], 0)

    def test_no_fabricated_sources(self):
        d = j("p318_w200_targeted_probe_2026-12-02.json")
        self.assertEqual(d["pairs_with_any_staged_source"], 0)
        self.assertGreater(d["tape_state_counts"]["NO_TRADES_IN_TAPE"], 0)


class TestP318Sypnl(unittest.TestCase):
    def test_decision(self):
        d = j("p318_sypnl_decision_2026-12-02.json")
        self.assertEqual(d["decision"], "PROPOSE_CLOSE_1385_HOLD_P315_1383")
        self.assertEqual(d["correction_request"]["proposed_value"], "1385")
        v = d["values"]
        self.assertEqual(v["hf_time_order_close"], "1385")
        self.assertEqual(v["quarantine_official_close"], "1385.0")
        self.assertEqual(d["admitted_records"], 0)


class TestP318Certification(unittest.TestCase):
    def test_counts(self):
        d = j("p318_field_certification_2026-12-02.json")
        self.assertEqual(d["input_requests"], 8348)
        total = d["certified"] + sum(d["rejected"].values())
        self.assertEqual(total, 8348)
        self.assertEqual(d["admitted_records"], 0)

    def test_ca_rejection_dominant(self):
        d = j("p318_field_certification_2026-12-02.json")
        # NICL/NABIL CA-flagged pairs dominate the missing-pair set
        self.assertGreater(d["rejected"]["CA_BASIS_UNRESOLVED"],
                           d["certified"])

    def test_certified_have_provenance(self):
        p = Path("/Users/mac/Desktop/Nepse Elite V3.01/"
                 "Nepse-master-data/data/staging/p318_priority_2026-12-02/"
                 "p318_certified_field_requests_2026-12-02.json")
        if not p.exists():
            self.skipTest("staging outside checkout")
        reqs = json.loads(p.read_text())["requests"]
        self.assertTrue(all(r["provenance_level"] for r in reqs))
        self.assertTrue(all(r["bound_artifacts"] for r in reqs))
        self.assertTrue(all("G_FS" in r["supporting_groups_certified"]
                            for r in reqs))


class TestP318P170(unittest.TestCase):
    def test_reassessment_covers_pairs(self):
        d = j("p318_p170_reassessment_2026-12-02.json")
        total = sum(d["pair_counts_by_group"].values())
        self.assertEqual(total, 42483)
        self.assertEqual(d["admitted_records"], 0)


class TestP318Handoff(unittest.TestCase):
    def test_handoff_and_manifest(self):
        h = j("p318_agent8_handoff_2026-12-02.json")
        self.assertIn("june26_2026", h)
        self.assertIn("unresolved_dependency_register", h)
        self.assertEqual(h["admitted_records"], 0)
        man = j("p318_review_manifest_2026-12-02.json")
        import hashlib
        for name, hh in man["artifacts"].items():
            actual = hashlib.sha256((EV / name).read_bytes()).hexdigest()
            self.assertEqual(actual, hh, name)


if __name__ == "__main__":
    unittest.main()
