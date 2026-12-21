import unittest
from tools.agent2_price_methodology import classify,missing_contracts
from decimal import Decimal
import hashlib
class PriceMethodologyTests(unittest.TestCase):
    def test_no_rule(self):
        self.assertEqual(classify("2026-07-24","100",True),"EMPIRICAL_MATCH_ONLY")
    def test_price_limits_not_extrema(self):
        self.assertEqual(classify("2026-07-24","100",True,{"methodology":"PRICE_LIMITS"},b"notice"),"EMPIRICAL_MATCH_ONLY")
    def receipt(self):
        return dict(primary_sha256=hashlib.sha256(b"notice").hexdigest(),independent_acceptance="VERIFIED",methodology="DAILY_EXTREMA_EXCLUDES_ODD_LOT",effective_from="2026-01-01",effective_to="2026-12-31",board_lot=10,instrument_face_value_verified=True)
    def test_effective_date(self):
        self.assertEqual(classify("2025-07-24","100",True,self.receipt(),b"notice"),"EMPIRICAL_MATCH_ONLY")
    def test_wrong_lot(self):
        self.assertEqual(classify("2026-07-24","10",True,self.receipt(),b"notice"),"EMPIRICAL_MATCH_ONLY")
    def test_receipt_not_automatic_authentication(self):
        self.assertEqual(classify("2026-07-24","100",True,self.receipt(),b"notice"),"PRIMARY_RULE_RECEIPT_REVIEW_REQUIRED")
    def test_hash_mismatch(self):
        self.assertEqual(classify("2026-07-24","100",True,self.receipt(),b"other"),"EMPIRICAL_MATCH_ONLY")
    def test_missing_contract(self):
        a={"1":("A","1","2",Decimal(2),Decimal(3),Decimal(6))}
        self.assertEqual(missing_contracts(a,{})[0]["amount"],"6")
