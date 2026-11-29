import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone
from master_admission import evaluate, digest, registry, read_csv, assign_tier, cross_source_keys, TIER_A, TIER_B, TIER_C, TIER_D

class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.row = dict(security_id="1", symbol="ABC", trade_date="2026-01-01", price_basis="raw", open="10", high="12", low="9", close="11", volume="100", source_id="s", source_record="1", captured_at="2026-01-01T12:00:00+05:45", available_at="2026-01-01T13:00:00+05:45")
        fields = ["symbol","trade_date","price_basis","open","high","low","close","volume"]
        data = (",".join(fields)+"\n"+",".join(self.row[k] for k in fields)+"\n").encode()
        (self.root/"raw.csv").write_bytes(data)
        self.sources = {"s":dict(local_path="raw.csv",sha256=digest(data),commit="a"*40,repository="owner/repo",source_path="raw.csv")}
        self.ids = {"1":{"symbol":"ABC"}}
    def run_rows(self, rows, cross_source=None):
        return evaluate(rows,self.ids,self.sources,self.root,datetime(2026,1,2,tzinfo=timezone.utc),cross_source=cross_source)
    def reasons(self, row):
        return self.run_rows([row])["records"][0]["reasons"]
    def test_hold_even_valid(self):
        r=self.run_rows([self.row])
        self.assertEqual(r["admitted"],0)
        self.assertEqual(r["records"][0]["status"],"HOLD")
        self.assertIn("independent_release_gate_not_implemented",r["records"][0]["reasons"])
    def test_duplicate(self):
        for r in self.run_rows([self.row,self.row])["records"]:
            self.assertIn("duplicate_or_conflicting_business_key",r["reasons"])
    def test_conflict(self):
        for r in self.run_rows([self.row,dict(self.row,close="12")])["records"]:
            self.assertIn("duplicate_or_conflicting_business_key",r["reasons"])
    def test_geometry(self):
        self.assertIn("invalid_ohlcv",self.reasons(dict(self.row,low="11")))
    def test_nan(self):
        self.assertIn("invalid_ohlcv",self.reasons(dict(self.row,open="NaN")))
    def test_hash(self):
        self.sources["s"]["sha256"]="0"*64
        self.assertIn("missing_or_invalid_evidence",self.reasons(self.row))
    def test_traversal(self):
        self.sources["s"]["local_path"]="../raw.csv"
        self.assertIn("missing_or_invalid_evidence",self.reasons(self.row))
    def test_source_mismatch(self):
        self.assertIn("source_record_mismatch",self.reasons(dict(self.row,close="12")))
    def test_identity(self):
        self.assertIn("outside_current_equity_snapshot",self.reasons(dict(self.row,security_id="2")))
    def test_future(self):
        self.assertIn("point_in_time_violation",self.reasons(dict(self.row,available_at="2027-01-01T00:00:00+00:00")))
    def test_tier_partial_without_evidence(self):
        r=self.run_rows([self.row])
        self.assertEqual(r["records"][0]["tier"],TIER_C)
        self.assertEqual(r["tiers"],{TIER_C:1})
    def test_tier_quarantine_on_invalid(self):
        r=self.run_rows([dict(self.row,low="11")])
        self.assertEqual(r["records"][0]["tier"],TIER_D)
    def test_tier_quarantine_on_duplicate(self):
        r=self.run_rows([self.row,self.row])
        self.assertTrue(all(x["tier"]==TIER_D for x in r["records"]))
    def test_tier_cross_source(self):
        from decimal import Decimal
        cs={("ABC","2026-01-01"):(Decimal(10),Decimal(12),Decimal(9),Decimal(11))}
        r=self.run_rows([self.row],cross_source=cs)
        self.assertEqual(r["records"][0]["tier"],TIER_B)
    def test_tier_cross_source_ohlc_mismatch(self):
        from decimal import Decimal
        cs={("ABC","2026-01-01"):(Decimal(10),Decimal(12),Decimal(9),Decimal(99))}
        r=self.run_rows([self.row],cross_source=cs)
        self.assertEqual(r["records"][0]["tier"],TIER_C)
    def test_tier_a_only_scope_and_release_reasons(self):
        self.assertEqual(assign_tier(["quarantine_scope_independent_acceptance_required","independent_release_gate_not_implemented"]),TIER_A)
    def test_cross_source_keys_loader(self):
        p=self.root/"consensus.csv"
        p.write_text("symbol,date,ledger_open,ledger_high,ledger_low,ledger_close,chukul_all_ohlc_match,sharesansar_all_ohlc_match\nABC,2026-01-01,10,12,9,11,true,\nXYZ,2026-01-02,1,2,1,2,,true\nNOPE,2026-01-03,1,2,1,2,false,false\n")
        keys=cross_source_keys(p)
        self.assertEqual(set(keys),{("ABC","2026-01-01"),("XYZ","2026-01-02")})
    def test_registry_pin(self):
        with self.assertRaises(ValueError):
            registry(b"symbol,security_id\nABC,1\n")
    def test_duplicate_headers(self):
        with self.assertRaises(ValueError):
            read_csv(b"a,a\n1,2\n")
    def test_malformed_csv(self):
        with self.assertRaises(ValueError):
            read_csv(b"a,b\n1\n")

if __name__ == "__main__":
    unittest.main()
