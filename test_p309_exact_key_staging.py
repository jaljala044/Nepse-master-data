import csv
import json
import tempfile
import unittest
from pathlib import Path

from tools import p309_exact_key_staging as st


class TestP309ExactKeyStaging(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.recon = root / "recon"
        self.recon.mkdir()
        self.disposition = root / "disp.csv"
        self.out = root / "out"
        self._orig_recon, self._orig_disp = st.RECON_DIR, st.DISPOSITION
        st.RECON_DIR = self.recon
        st.DISPOSITION = self.disposition

    def tearDown(self):
        st.RECON_DIR, st.DISPOSITION = self._orig_recon, self._orig_disp
        self.tmp.cleanup()

    def _write_recon(self, date, rows):
        fields = ["date", "symbol", "low", "volume", "turnover", "txn_count"]
        with open(self.recon / f"{date}.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)

    def _write_disp(self, rows):
        fields = ["gap_id", "trade_date", "symbol", "field", "recon",
                  "control", "srijan", "socrateai", "legacy_proposal",
                  "candidate_value", "disposition", "status", "admitted_records"]
        with open(self.disposition, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)

    def _disp_row(self, **kw):
        r = {"gap_id": "g", "trade_date": "2020-01-01", "symbol": "AAA",
             "field": "low", "recon": "1", "control": "2", "srijan": "2",
             "socrateai": "2", "legacy_proposal": "2", "candidate_value": "2",
             "disposition": "CANDIDATE_CHANGE_TO_CONTROL",
             "status": "NUMERICALLY_VERIFIED", "admitted_records": "0"}
        r.update(kw)
        return r

    def test_apply_verify_rollback(self):
        self._write_recon("2020-01-01", [
            {"date": "2020-01-01", "symbol": "AAA", "low": "1.0",
             "volume": "10", "turnover": "100.0", "txn_count": "2"},
            {"date": "2020-01-01", "symbol": "BBB", "low": "5.0",
             "volume": "7", "turnover": "35.0", "txn_count": "1"},
        ])
        self._write_disp([self._disp_row()])
        rows = st.load_dispositions(self.disposition)
        st.apply_corrections(self.out, rows)
        staged = list(csv.DictReader(open(self.out / "2020-01-01.csv")))
        self.assertEqual(staged[0]["low"], "2")
        self.assertEqual(staged[1]["low"], "5.0")  # unaffected
        # manifest records source/output hashes and changed fields
        manifest = json.loads((self.out / st.MANIFEST_NAME).read_text())
        self.assertEqual(manifest["admitted_records"], 0)
        self.assertEqual(len(manifest["files"][0]["changed_rows"]), 1)
        # verify passes (manifest stores absolute paths outside repo root)
        self.assertTrue(st.verify(self.out)["ok"])
        # idempotent replay produces identical output hash
        h1 = manifest["files"][0]["output_sha256"]
        st.apply_corrections(self.out, rows)
        m2 = json.loads((self.out / st.MANIFEST_NAME).read_text())
        self.assertEqual(m2["files"][0]["output_sha256"], h1)
        # rollback removes staging, sources verified
        res = st.rollback(self.out)
        self.assertTrue(res["ok"])
        self.assertFalse(self.out.exists())
        self.assertTrue((self.recon / "2020-01-01.csv").exists())

    def test_unverified_rows_not_applied(self):
        self._write_recon("2020-01-01", [
            {"date": "2020-01-01", "symbol": "AAA", "low": "1.0",
             "volume": "10", "turnover": "100.0", "txn_count": "2"},
        ])
        self._write_disp([self._disp_row(status="PENDING_NUMERICAL_ACCEPTANCE")])
        rows = st.load_dispositions(self.disposition)
        manifest = st.apply_corrections(self.out, rows)
        self.assertEqual(manifest["files"], [])
        self.assertFalse((self.out / "2020-01-01.csv").exists())


if __name__ == "__main__":
    unittest.main()
