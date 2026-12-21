import unittest
from tools.historical_gap_audit.value_certification import certify_values

class ValueCertificationTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(symbol="AAA", security_id="1", trade_date="2025-01-02",
                        price_basis="RAW_UNADJUSTED", open="10", high="12",
                        low="9", close="11", volume="100", turnover="1100")
        self.a = dict(self.row, provider_id="A")
        self.b = dict(self.row, provider_id="B")
    def test_exact_independent_match(self):
        result = certify_values(self.row, [self.a, self.b], verified_lineages={"A":"x","B":"y"})
        self.assertEqual(result["ohlc_status"], "OHLC_CROSS_VERIFIED")
        self.assertEqual(result["fields"]["turnover"]["status"], "CROSS_VERIFIED")
        self.assertFalse(result["admission_authorized"])
    def test_shared_lineage(self):
        result = certify_values(self.row, [self.a, self.b], verified_lineages={"A":"x","B":"x"})
        self.assertEqual(result["fields"]["turnover"]["status"], "MATCHED_LINEAGE_UNVERIFIED")
    def test_owner_only_fields(self):
        owner = dict(symbol="AAA",security_id="1",trade_date="2025-01-02",price_basis="RAW_UNADJUSTED",decision="OWNER_VERIFIED",evidence_id="owner-1",turnover="1100")
        result = certify_values(self.row, [], owner)
        self.assertEqual(result["fields"]["turnover"]["status"], "OWNER_VERIFIED")
        self.assertEqual(result["ohlc_status"], "UNVERIFIED")
    def test_conflict_overrides_match(self):
        result = certify_values(self.row,[self.a,self.b,dict(self.row,provider_id="C",turnover="1099")],verified_lineages={"A":"x","B":"y"})
        self.assertEqual(result["fields"]["turnover"]["status"],"CONFLICT_HOLD")
    def test_identity_basis_and_duplicate_rejected(self):
        for observations in ([dict(self.a,security_id="2")],[dict(self.a,price_basis="ADJUSTED")],[self.a,self.a]):
            with self.assertRaises(ValueError): certify_values(self.row,observations)
    def test_numeric_domains(self):
        for value in ("NaN","Infinity","-1",True,"1.5"):
            with self.assertRaises(ValueError): certify_values(dict(self.row,volume=value),[])
    def test_owner_not_implicit(self):
        with self.assertRaises(ValueError): certify_values(self.row,[],dict(self.row,evidence_id="owner-1"))
    def test_missing_value_not_promoted(self):
        result=certify_values(dict(self.row,turnover=""),[self.a,self.b],verified_lineages={"A":"x","B":"y"})
        self.assertEqual(result["fields"]["turnover"]["status"],"UNVERIFIED")
