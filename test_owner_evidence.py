import unittest
from tools.historical_gap_audit.owner_evidence import reconcile_owner

class OwnerEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.ledger=[dict(symbol="AAA",security_id="1",trade_date="2025-01-02")]
        self.row=dict(symbol="AAA",trade_date="2025-01-02",reported_open="10",reported_high="12",reported_low="9",reported_close="11",reported_volume="100",owner_turnover_npr="1100",owner_trade_status="OWNER_SUPPLIED",turnover_check="BASIC_BOUNDS_PASS",duplicate_status="NO_ADJACENT_REPEAT_FOUND",recovery_status="CLOSED_OWNER_SUPPLIED",certification_status="INDEPENDENT_VERIFICATION_PENDING",admission_status="NOT_ADMITTED",scanner_hold="YES",evidence_id="owner",source_id="source")
    def test_owner_supplied_not_certified(self):
        matches, summary=reconcile_owner(self.ledger,[self.row])
        self.assertEqual(summary["owner_turnover_total_npr"],"1100")
        item=matches[("AAA","1","2025-01-02")]
        self.assertEqual(item["owner_value_status"],"OWNER_SUPPLIED_PENDING_VERIFICATION")
        self.assertFalse(item["admission_authorized"])
    def test_ambiguous_identity_not_bound(self):
        matches, summary=reconcile_owner(self.ledger+[dict(self.ledger[0],security_id="2")],[self.row])
        self.assertEqual(matches,{})
        self.assertEqual(summary["owner_identity_counts"],{"AMBIGUOUS":1})
    def test_no_trade_and_conflict(self):
        for changes,status in [(dict(owner_trade_status="OWNER_CONFIRMED_NO_TRADE",owner_turnover_npr="0",owner_ohlc_override="NULL_NO_TRADE",owner_volume_override="0"),"OWNER_NO_TRADE_ASSERTION_HOLD"),(dict(turnover_check="EXTREME_PRICE_CONFLICT_HOLD"),"OWNER_CONFLICT_HOLD"),(dict(duplicate_status="SUSPECTED_REPEAT"),"OWNER_REPEAT_REVIEW_HOLD")]:
            _, summary=reconcile_owner(self.ledger,[dict(self.row,**changes)])
            self.assertEqual(summary["owner_status_counts"],{status:1})
    def test_duplicate_and_nonfinite_rejected(self):
        with self.assertRaises(ValueError): reconcile_owner(self.ledger,[self.row,self.row])
        with self.assertRaises(ValueError): reconcile_owner(self.ledger,[dict(self.row,owner_turnover_npr="NaN")])
