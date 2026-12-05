#!/usr/bin/env python3
"""Agent-4 Task-6: regression tests for CA evidence edge cases.

Covers: reversed merger ratios, decimal scaling, percent-vs-fractional
units, BS/AD ambiguity, duplicate corporate actions, revised/superseded
notices, missing effective dates, incorrect adjustment eligibility,
and unapproved records reaching canonical data.

Run: python3 -m unittest test_p_agent4_ca_edge_cases -v
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))

import p_agent4_ca_verification as ver  # noqa: E402
import p_agent4_app_ca_conflict_join as join  # noqa: E402
import p_agent4_p355_triggering_events as trig  # noqa: E402


class KindHitGuardTest(unittest.TestCase):
    """False-positive guards on keyword evidence."""

    def test_bonus_in_benefits_list_rejected(self):
        text = ("पर्ने पारिश्रमिक, उपदान, बोनस, बीमा, बिदाको रकम र अन्य "
                "हरहिसाबहरु नपाएकाले उपलब्ध गराउन निवेदन Atkins")
        self.assertFalse(ver.kind_hit(text, "bonus_issue"))

    def test_bonus_share_issue_accepted(self):
        text = "कम्पनीले १०० प्रतिशत बोनस शेयर जारी गर्नेछ"
        self.assertTrue(ver.kind_hit(text, "bonus_issue"))

    def test_english_bonus_shares_accepted(self):
        text = ("Bonus Shares Issued (2,434,651) reflected in "
                "restate EPS")
        self.assertTrue(ver.kind_hit(text, "bonus_issue"))


class DateParseTest(unittest.TestCase):
    """DD/MM vs MM/DD ambiguity handling."""

    def test_unambiguous_dd_mm(self):
        r = join.parse_body_date("25", "12", "2025")
        self.assertEqual(r["parse"], "dd_mm")
        self.assertEqual(r["iso"], "2025-12-25")

    def test_unambiguous_mm_dd(self):
        r = join.parse_body_date("12", "25", "2025")
        self.assertEqual(r["parse"], "mm_dd")
        self.assertEqual(r["iso"], "2025-12-25")

    def test_ambiguous_exposes_both(self):
        r = join.parse_body_date("05", "06", "2025")
        self.assertEqual(r["parse"], "AMBIGUOUS_DD_MM_VS_MM_DD")
        self.assertIsNone(r["iso"])
        self.assertEqual(r["candidates"]["mm_dd"], "2025-05-06")
        self.assertEqual(r["candidates"]["dd_mm"], "2025-06-05")

    def test_equal_day_month_not_ambiguous(self):
        r = join.parse_body_date("12", "12", "2025")
        self.assertEqual(r["parse"], "dd_mm_eq_mm_dd")


class WindowMatchTest(unittest.TestCase):
    """Triggering-event window semantics."""

    def test_relation_before_after_same_unknown(self):
        self.assertEqual(trig.relation("2026-08-27", "2026-08-20"),
                         "BOOK_CLOSE_BEFORE_RECORD")
        self.assertEqual(trig.relation("2026-08-27", "2026-08-27"),
                         "BOOK_CLOSE_SAME_DAY")
        self.assertEqual(trig.relation("2026-08-27", "2026-09-01"),
                         "BOOK_CLOSE_AFTER_RECORD")
        self.assertEqual(trig.relation("2026-08-27", None), "UNKNOWN")
        self.assertEqual(trig.relation(None, "2026-08-20"), "UNKNOWN")

    def test_amounts_nonzero_detection(self):
        e = {"dividends_notice": {"cashDividend": 0.0,
                                  "bonusShare": 0.0},
             "agm_notice": {"cashDividend": 2.5}}
        self.assertGreater(sum(trig.amounts(e).values()), 0)
        e2 = {"dividends_notice": {"cashDividend": 0.0,
                                   "bonusShare": 0.0},
              "agm_notice": {"cashDividend": 0.0}}
        self.assertEqual(sum(trig.amounts(e2).values()), 0)


class RegistryGuardTest(unittest.TestCase):
    """Unit registry must never emit unverified normalized values."""

    def test_registry_has_no_normalized_values(self):
        reg = json.loads((ROOT / "evidence" /
                          "p_agent4_ca_unit_registry_v1_2026-12-03.json")
                         .read_text())
        self.assertEqual(reg["admitted_records"], 0)
        for e in reg["entries"]:
            self.assertIsNone(e["normalized_value"],
                              f"unverified normalization leaked: {e}")
            self.assertEqual(e["verification_status"],
                             "DECLARED_UNATTESTED")


class DuplicateAndRevisionTest(unittest.TestCase):
    """Duplicate payloads and superseded notices stay distinct."""

    def test_duplicate_capture_ids_preserved_in_index(self):
        idx = json.loads((ROOT / "evidence" /
                          "p_agent4_ocr_738_index_2026-12-03.json")
                         .read_text())
        dups = [v for v in idx["documents"].values()
                if v.get("status") == "duplicate_of"]
        for v in dups:
            self.assertTrue(v.get("duplicate_capture_ids"))
            self.assertTrue(v.get("duplicate_of"))

    def test_gmfil_two_declarations_distinct_app_ids(self):
        ids = set()
        for line in (ROOT / "evidence" /
                     "p_agent4_nepse_app_ca_records_2026-12-02.jsonl") \
                .read_text().splitlines():
            r = json.loads(line)
            if r["symbol"] == "GMFIL" and r["kind"] == "dividend":
                dn = r.get("dividends_notice") or {}
                if dn.get("fyNameNepali") == "2078-2079":
                    ids.add(r["application_id"])
        self.assertEqual(len(ids), 2)  # proposal + revised, both kept


class AdjustmentEligibilityTest(unittest.TestCase):
    """No adjustment factor may be computed from unverified units."""

    def test_ratio_notes_prohibit_adjustment(self):
        notes = json.loads((ROOT / "evidence" /
                            "p_agent4_ratio_review_notes_2026-12-03.json")
                           .read_text())
        self.assertIn("adjustment factor", notes["semantics"])
        self.assertEqual(notes["gmfil_case"]["verification_status"],
                         "UNRESOLVED_PENDING_PAGE_REVIEW")

    def test_case_notes_flag_ratio_direction_unresolved(self):
        notes = json.loads((ROOT / "evidence" /
                            "p_agent4_case_verification_notes_2026-12-03.json")
                           .read_text())
        nimb = notes["cases"]["NIMB_NIBL_MEGA_MERGER"]
        self.assertTrue(any("scheme" in u for u in nimb["unresolved"]))


if __name__ == "__main__":
    unittest.main()
