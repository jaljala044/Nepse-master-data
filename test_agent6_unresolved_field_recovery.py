"""Regression tests for tools/agent6_unresolved_field_recovery.py."""
import csv
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import agent6_unresolved_field_recovery as m  # noqa: E402


class TestTurnoverMatch(unittest.TestCase):
    def test_exact_match(self):
        self.assertTrue(m.turnover_match(4694299, 4694299))

    def test_rounding_noise_within_tolerance(self):
        # observed noise: <=8 abs on ~1e8 values
        self.assertTrue(m.turnover_match(115304716, 115304720))
        self.assertTrue(m.turnover_match(807, 809))  # abs<=10 floor

    def test_genuine_conflict_rejected(self):
        # AHPC 2015-07-27: floorsheet 1,577,545 vs published 2,002,198 (21%)
        self.assertFalse(m.turnover_match(1577545, 2002198))
        # NBL 2016-05-25: 62.7M vs 67.4M (6.9%)
        self.assertFalse(m.turnover_match(62777202, 67422096))
        # API 2016-08-01: 0.29% relative — above the 0.05% bound
        self.assertFalse(m.turnover_match(13972674, 14012994))

    def test_none_rejected(self):
        self.assertFalse(m.turnover_match(None, 100))
        self.assertFalse(m.turnover_match(100, None))


class TestVerdicts(unittest.TestCase):
    def _pub(self, chukul=None, srijan=None):
        return {"chukul": {"close": chukul, "turnover": chukul} if chukul is not None else None,
                "srijan": {"close": srijan, "turnover": srijan} if srijan is not None else None,
                "floorsheet_recon": None}

    def test_close_corroborates_srijan_only(self):
        v = m.close_verdict(350, self._pub(chukul=342, srijan=350))
        self.assertEqual(v["verdict"], "FLOORSHEET_CORROBORATES_SRIJAN_ONLY")
        self.assertEqual(v["dissenting_published"], {"chukul": 342})

    def test_close_third_value(self):
        v = m.close_verdict(410, self._pub(chukul=409))
        self.assertEqual(v["verdict"], "FLOORSHEET_THIRD_VALUE")

    def test_close_no_floorsheet(self):
        v = m.close_verdict(None, self._pub(chukul=409, srijan=410))
        self.assertEqual(v["verdict"], "NO_FLOORSHEET_DATA")

    def test_turnover_dedup_consensus(self):
        pub = {"chukul": None,
               "srijan": {"turnover": 4694299},
               "floorsheet_recon": {"turnover": 4897549}}
        v = m.turnover_verdict(4897549, 4897549, 4694299, pub,
                               pub["floorsheet_recon"])
        self.assertEqual(v["verdict"], "ALL_PUBLISHED_MATCH_DEDUP_TURNOVER")
        self.assertEqual(v["published_matching_dedup"], ["srijan"])

    def test_turnover_no_match(self):
        pub = {"chukul": None,
               "srijan": {"turnover": 2002198},
               "floorsheet_recon": None}
        v = m.turnover_verdict(1577545, 1577545, 1577545, pub, None)
        self.assertEqual(v["verdict"], "NO_PUBLISHED_MATCHES_FLOORSHEET")

    def test_turnover_match_kind_exact_vs_tolerance(self):
        self.assertEqual(m.turnover_match_kind(4694299, 4694299), "EXACT")
        self.assertEqual(m.turnover_match_kind(115304716, 115304720),
                         "TOLERANCE")
        self.assertIsNone(m.turnover_match_kind(1577545, 2002198))

    def test_open_single_source_label(self):
        pub = {"chukul": {"open": 399}, "srijan": None,
               "floorsheet_recon": None}
        v = m.open_record(pub)
        self.assertEqual(v["verdict"],
                         "SINGLE_PUBLISHED_SOURCE_NO_NEW_EVIDENCE")
        pub2 = {"chukul": {"open": 399}, "srijan": {"open": 401},
                "floorsheet_recon": None}
        self.assertEqual(m.open_record(pub2)["verdict"],
                         "BLOCKED_NO_VERIFIED_CHRONOLOGY")


@unittest.skipUnless(
    (ROOT / "evidence/agent6_correction_candidates_2026-12-01.csv").exists(),
    "recovery evidence not generated")
class TestRealEvidence(unittest.TestCase):
    CAND = ROOT / "evidence/agent6_correction_candidates_2026-12-01.csv"
    REC = ROOT / "evidence/agent6_unresolved_field_recovery_2026-12-01.csv"

    def test_candidate_counts_pinned(self):
        rows = list(csv.DictReader(open(self.CAND)))
        closes = [r for r in rows if r["field"] == "close"]
        turns = [r for r in rows if r["field"] == "turnover"]
        self.assertEqual(len(closes), 172)
        self.assertEqual(len(turns), 119)
        # every candidate carries the review gate and admitted_records=0
        for r in rows:
            self.assertEqual(r["admitted_records"], "0")
            self.assertIn("independent_reviewer", r["requires"])

    def test_known_close_candidate(self):
        rows = list(csv.DictReader(open(self.CAND)))
        hit = [r for r in rows if r["gap_id"] == "P266-OHV-2015-04-22-AHPC"]
        self.assertEqual(len(hit), 1)
        r = hit[0]
        self.assertEqual(r["field"], "close")
        self.assertEqual(r["candidate_value"], "350")
        self.assertEqual(r["floorsheet_close_maxid"], "350")
        self.assertEqual(r["chukul_close"], "342")
        self.assertEqual(r["srijan_close"], "350")

    def test_recovery_rows_cover_all_fields(self):
        rows = list(csv.DictReader(open(self.REC)))
        fields = {r["field"] for r in rows}
        self.assertEqual(fields, {"open", "close", "turnover"})
        self.assertEqual(len(rows), 567)
        # opens must remain blocked or single-source (never fabricated)
        opens = [r for r in rows if r["field"] == "open"]
        self.assertTrue(all("BLOCKED" in r["verdict"] or "SINGLE" in r["verdict"]
                            or "AGREE" in r["verdict"] for r in opens))

    def test_candidates_carry_bindings_and_flags(self):
        rows = list(csv.DictReader(open(self.CAND)))
        for r in rows:
            self.assertTrue(r["source_sha256"], r["gap_id"])
            self.assertIn("DERIVATION_FROM_EXISTING_FLOORSHEET", r["evidence_class"])
            self.assertEqual(r["verification_status"],
                             "RESEARCH_EVIDENCE_PENDING_INDEPENDENT_REVIEW")
            self.assertIn("AGENT4", r["ca_dependency"])
        closes = [r for r in rows if r["field"] == "close"]
        self.assertTrue(all(r["agent7_flag"] for r in closes))
        # turnover rows distinguish exact vs tolerance agreement
        turns = [r for r in rows if r["field"] == "turnover"]
        self.assertTrue(all("=" in r["match_kind"] for r in turns))

    def test_open_accounting_258(self):
        summary = json.loads(
            (ROOT / "evidence/agent6_unresolved_field_recovery_2026-12-01.json")
            .read_text())
        acct = summary["open_accounting"]
        self.assertEqual(acct["total_unresolved_open_fields"], 258)
        self.assertEqual(acct["blocked_no_verified_chronology"], 257)
        self.assertEqual(len(acct["single_published_source"]), 1)
        handoff = json.loads(
            (ROOT / "evidence/agent6_final_handoff_v1.json").read_text())
        self.assertEqual(handoff["version"], "agent6_final_handoff_v1")
        self.assertEqual(handoff["counts"]["candidates_total"], 291)


if __name__ == "__main__":
    unittest.main()
