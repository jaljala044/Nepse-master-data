import json
import unittest
from copy import deepcopy
from tools.p_chatgpt_ca_page_review import load_review, apply_reviews, RAW


class TestPageReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review = load_review()
        cls.raw = json.loads(RAW.read_text())

    def test_six_page_hashes_and_entitlement_arithmetic(self):
        self.assertEqual(len(self.review["pages"]), 6)
        self.assertEqual(self.review["admitted_records"], 0)
        self.assertTrue(all(not p["actionable"] for p in
                            self.review["distribution_reviews"] + self.review["merger_reviews"]))

    def test_only_two_exact_filings_changed(self):
        result = apply_reviews(self.raw, self.review)
        self.assertEqual(result["page_review_count"], 2)
        for old, new in zip(self.raw["results"], result["results"]):
            if old["application_id"] in (19790, 19936) and old["symbol"] == "GMFIL":
                self.assertFalse(new["unit_checks"]["bonus_x100_pct_match"])
                self.assertTrue(new["unit_checks"]["bonus_direct_pct_match"])
                self.assertEqual(new["original_ocr_unit_checks"], old["unit_checks"])
                self.assertFalse(new["actionable"])
            else:
                self.assertEqual(old, new)

    def test_wrong_filing_source_rejected(self):
        changed = deepcopy(self.raw)
        row = next(r for r in changed["results"] if r["application_id"] == 19790 and r["symbol"] == "GMFIL")
        row["source_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "reviewed_application_missing_or_changed"):
            apply_reviews(changed, self.review)

    def test_changed_app_amount_rejected(self):
        changed = deepcopy(self.raw)
        row = next(r for r in changed["results"] if r["application_id"] == 19936 and r["symbol"] == "GMFIL")
        row["ratios"]["dividends_notice.bonusShare"] = 650
        with self.assertRaisesRegex(ValueError, "reviewed_app_values_changed"):
            apply_reviews(changed, self.review)

    def test_no_merger_lifecycle_clearance(self):
        by_doc = {p["doc_id"]: p for p in self.review["merger_reviews"]}
        self.assertEqual(by_doc[56523]["ratio_transcribed"], "1:0.90")
        self.assertEqual(by_doc[66007]["event_date_bs"], "2080-12-18")
        self.assertIsNone(by_doc[58574]["trading_resumption_date"])
        self.assertIsNone(by_doc[66007]["effective_date"])
