import unittest
from calendar_adapter import reconcile,pinned

class CalendarTests(unittest.TestCase):
    def setUp(self):
        self.b=[dict(date="2026-01-01",status="project_accepted_open",evidence_uri="fixture"),dict(date="2026-01-02",status="verified_exceptional_closed",evidence_uri="fixture")]
        self.p=[dict(date="2026-01-01",status="verified_open",total_trades="1",total_traded_quantity="2",evidence_uri="fixture",verified_at_utc="2026-01-01T18:00:00Z")]
    def test_merge(self):
        r=reconcile(self.b,self.p)
        self.assertEqual(len(r),2)
        self.assertEqual(r[0]["status"],"VERIFIED_OPEN")
        self.assertEqual(r[1]["status"],"CLOSED")
    def test_research_only(self):
        self.assertEqual(reconcile(self.b,[])[0]["status"],"PROJECT_ACCEPTED_OPEN")
    def test_duplicate(self):
        with self.assertRaises(ValueError): reconcile(self.b+self.b,self.p)
    def test_closure_conflict(self):
        self.p[0]["date"]="2026-01-02"
        with self.assertRaises(ValueError): reconcile(self.b,self.p)
    def test_zero_trade(self):
        self.p[0]["total_trades"]="0"
        with self.assertRaises(ValueError): reconcile(self.b,self.p)
    def test_pin(self):
        with self.assertRaises(ValueError): pinned(b"bad","0"*40)
