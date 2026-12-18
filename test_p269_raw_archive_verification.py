import gzip
import json
import tempfile
import unittest
from pathlib import Path

from tools.p269_raw_archive_verification import (
    MISSING_DATES, date_tokens, parse_kaggle_floorsheet, probe_candidate,
    broker_code_ok, validate,
)

ROOT = Path(__file__).resolve().parent


class TestP269Evidence(unittest.TestCase):
    def test_validate_committed_evidence(self):
        r = validate()
        self.assertEqual(r["dates"], 13)
        self.assertEqual(r["work_a"], 6)
        self.assertEqual(r["work_b"], 7)
        self.assertEqual(r["admitted_records"], 0)

    def test_work_a_hashes_and_reconciliation(self):
        d = json.loads((ROOT / "evidence/p269_raw_archive_verification_2026-12-01.json").read_text())
        wa = d["work_a"]["dates"]
        self.assertEqual(len(wa), 6)
        for r in wa:
            self.assertTrue(r["sha256"])
            self.assertTrue(all(v for k, v in r["manifest_checks"].items() if k.endswith("match")))
            self.assertTrue(r["p213_reconciliation"]["match"])
            self.assertEqual(r["p269_disposition"] in ("RECOVERED", "PARTIAL"), True)

    def test_work_b_verified_open_no_transaction_floorsheet(self):
        d = json.loads((ROOT / "evidence/p269_raw_archive_verification_2026-12-01.json").read_text())
        wb = d["work_b"]["dates"]
        self.assertEqual({r["trade_date"] for r in wb}, set(MISSING_DATES))
        for r in wb:
            self.assertEqual(r["calendar_status"], "VERIFIED_OPEN")
            self.assertEqual(r["floorsheet_transaction_rows_found"], 0)
            self.assertGreaterEqual(r["floorsheet_header_only_count"], 1)
        self.assertEqual(d["work_b"]["totals"]["floorsheet_transaction_rows"], 0)

    def test_zero_admission(self):
        d = json.loads((ROOT / "evidence/p269_raw_archive_verification_2026-12-01.json").read_text())
        self.assertEqual(d["admitted_records"], 0)
        self.assertFalse(d["production_activation"])


class TestP269Helpers(unittest.TestCase):
    def test_date_tokens_cover_formats(self):
        toks = date_tokens("2016-08-09")
        self.assertIn("2016_08_09", toks)
        self.assertIn("2016-08-09", toks)
        self.assertIn("20160809", toks)
        self.assertIn("09-08-2016", toks)

    def test_broker_code_ok(self):
        self.assertTrue(broker_code_ok("36"))
        self.assertTrue(broker_code_ok("36.0"))
        self.assertFalse(broker_code_ok(""))
        self.assertFalse(broker_code_ok("ABC"))
        self.assertFalse(broker_code_ok("1000"))

    def test_parse_kaggle_floorsheet_synthetic(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "2015_05_25_floorsheet.csv"
            p.write_text(
                "#,Transact. No.,Symbol,Buyer,Seller,Quantity,Rate,Amount,Date\n"
                "1,201505250000001,ADBL,10,20,5,100,500,2015-05-25\n"
                "2,201505250000002,ADBL,20,30,5,100,500,2015-05-25\n")
            out = parse_kaggle_floorsheet(p, "2015-05-25")
            self.assertTrue(out["header_ok"])
            self.assertEqual(out["data_rows"], 2)
            self.assertEqual(out["exceptions"], {})
            self.assertEqual(out["aggregates"]["ADBL"]["txn_count"], 2)

    def test_probe_candidate_roles(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            fs = td / "2016-08-09.csv"
            fs.write_text("date,transaction_no,symbol,buyer,seller,quantity,rate,amount\n")
            self.assertEqual(probe_candidate(fs)["candidate_role"], "FLOORSHEET_HEADER_ONLY")
            ohlcv = td / "2016-08-09.csv"
            ohlcv.write_text("date,symbol,open,high,low,close,volume,turnover\n2016-08-09,ADBL,1,2,1,2,3,4\n")
            self.assertEqual(probe_candidate(ohlcv)["candidate_role"], "OHLCV_OR_INDEX")
            gz = td / "2016-08-09.csv.gz"
            gz.write_bytes(gzip.compress(b"#,Transact. No.,Symbol,Buyer,Seller,Quantity,Rate,Amount,Date\n1,201608090000001,ADBL,1,2,1,1,1,2016-08-09\n"))
            self.assertEqual(probe_candidate(gz)["candidate_role"], "FLOORSHEET_WITH_ROWS")


if __name__ == "__main__":
    unittest.main()
