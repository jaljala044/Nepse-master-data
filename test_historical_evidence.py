import unittest
from datetime import datetime, timezone
from historical_evidence import check

class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.asof = datetime(2026, 1, 3, tzinfo=timezone.utc)
        self.row = dict(security_id="1", symbol="ABC", trade_date="2026-01-02")
        common = dict(available_at="2026-01-02T18:00:00+05:45", evidence_ref="fixture")
        self.e = dict(lifecycle=[dict(common,security_id="1",symbol="ABC",effective_from="2025-01-01",effective_to="",instrument_type="Equity",status="TRADING",review_status="VERIFIED")],sessions=[dict(common,trade_date="2026-01-02",status="VERIFIED_OPEN")],exceptions=[],repeats=[])
    def reasons(self):
        return check(self.row,self.e,self.asof)
    def test_matching_evidence_still_requires_review(self):
        self.assertEqual(self.reasons(),["quarantine_scope_independent_acceptance_required"])
    def test_missing_evidence(self):
        self.assertIn("quarantine_inventory_missing",check(self.row,None,self.asof))
    def test_before_listing(self):
        self.e["lifecycle"][0]["effective_from"]="2026-02-01"
        self.assertIn("lifecycle_missing_conflicting_or_ineligible",self.reasons())
    def test_suspension(self):
        self.e["lifecycle"][0]["status"]="SUSPENDED"
        self.assertIn("lifecycle_missing_conflicting_or_ineligible",self.reasons())
    def test_overlap(self):
        self.e["lifecycle"] *= 2
        self.assertIn("lifecycle_missing_conflicting_or_ineligible",self.reasons())
    def test_closed(self):
        self.e["sessions"][0]["status"]="CLOSED"
        self.assertIn("session_not_verified_open",self.reasons())
    def test_duplicate_calendar(self):
        self.e["sessions"] *= 2
        self.assertIn("session_not_verified_open",self.reasons())
    def test_future_evidence(self):
        self.e["sessions"][0]["available_at"]="2027-01-01T00:00:00+00:00"
        self.assertIn("session_not_verified_open",self.reasons())
    def test_exception(self):
        self.e["exceptions"].append(dict(self.row))
        self.assertIn("exceptions_quarantine_match",self.reasons())
    def test_repeat(self):
        self.e["repeats"].append(dict(self.row,symbol="OLD"))
        self.assertIn("repeats_quarantine_match",self.reasons())
    def test_malformed(self):
        self.e["sessions"][0]["trade_date"]="bad"
        self.assertIn("malformed_historical_evidence",self.reasons())
