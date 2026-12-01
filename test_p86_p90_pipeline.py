import unittest
from session_execution_grouping import group_executions
from repeated_session_classifier import classify_repeated
from lifecycle_coverage import audit_coverage

class PipelineTests(unittest.TestCase):
    def test_session_separation(self):
        rows=[dict(symbol="X",trade_date="2026-04-29",contract_id="1",timestamp="2026-04-29T10:40:00+05:45",event_type="EXECUTION",session="PREOPEN",price="100",quantity="2",amount="200"),dict(symbol="X",trade_date="2026-04-29",contract_id="2",timestamp="2026-04-29T11:01:00+05:45",event_type="EXECUTION",session="REGULAR",price="101",quantity="2",amount="202")]
        self.assertEqual(len(group_executions(rows)),2)
    def test_repeated_sessions(self):
        rows=[dict(symbol="X",trade_date=d,open="1",high="1",low="1",close="1",volume="10") for d in ("2026-01-01","2026-01-02")]
        r=classify_repeated(rows,["2026-01-01","2026-01-02"])
        self.assertEqual(r[0]["classification"],"REPEATED_ON_ADJACENT_ACCEPTED_SESSIONS")
        self.assertFalse(r[0]["forward_fill"])
    def test_lifecycle_unverified(self):
        r=audit_coverage(["X"],{},["2026-01-01"],[])
        self.assertEqual(r[0]["status"],"LIFECYCLE_UNVERIFIED")
        self.assertIsNone(r[0]["eligible_sessions"])
    def test_lifecycle_count(self):
        life={"X":{"first_trade_date":"2026-01-02","last_trade_date":None,"evidence_ref":"source#1"}}
        r=audit_coverage(["X"],life,["2026-01-01","2026-01-02"],[{"symbol":"X","trade_date":"2026-01-02"}])
        self.assertEqual(r[0]["coverage_pct"],100.0)
    def test_session_reject_missing_timezone(self):
        r=dict(symbol="X",trade_date="2026-04-29",contract_id="1",timestamp="2026-04-29T10:40:00",event_type="EXECUTION",session="PREOPEN",price="100",quantity="2",amount="200")
        with self.assertRaises(ValueError): group_executions([r])
