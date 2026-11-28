import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone
from master_admission import evaluate, digest, registry, read_csv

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
    def run_rows(self, rows):
        return evaluate(rows,self.ids,self.sources,self.root,datetime(2026,1,2,tzinfo=timezone.utc))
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
