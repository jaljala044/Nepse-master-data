"""Regression tests for P126/P20 missing-session source verification."""
import csv
import gzip
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import p126_missing_session_source_verification as v  # noqa: E402

EV = ROOT / "evidence"
DATE_CSV = EV / "p126_missing_date_adjudication_2026-12-17.csv"
PATH_CSV = EV / "p126_missing_source_paths_2026-12-17.csv"
JSON_OUT = EV / "p126_missing_source_verification_2026-12-17.json"
P301 = EV / "p301_full_session_disposition_2026-12-16.csv"


class TestParsers(unittest.TestCase):
    def _tmp(self, suffix, content):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        p = Path(td.name) / ("f" + suffix)
        if suffix.endswith(".gz"):
            with gzip.open(p, "wt", newline="") as f:
                f.write(content)
        else:
            p.write_text(content)
        return p

    def test_srijan_daily_rows_and_symbols(self):
        p = self._tmp(".csv",
                      "date,symbol,open,high,low,close,volume,turnover\n"
                      "2015-06-01,ADBL,1,2,1,2,10,20\n"
                      "2015-06-01,AHPC,3,4,3,4,5,15\n")
        r = v.inspect_csv(p, "2015-06-01")
        self.assertEqual(r["schema_status"], "DAILY_OHLCV")
        self.assertEqual(r["row_count"], 2)
        self.assertEqual(r["symbol_count"], 2)
        self.assertEqual(r["date_identity_status"], "ALL_ROWS_MATCH")
        self.assertEqual(r["parse_status"], "OK")

    def test_floorsheet_txn_schema(self):
        p = self._tmp(".csv",
                      "date,transaction_no,symbol,buyer,seller,quantity,rate,amount\n"
                      "2015-06-01,T1,ADBL,1,2,10,100,1000\n")
        r = v.inspect_csv(p, "2015-06-01")
        self.assertEqual(r["schema_status"], "FLOORSHEET_TXN")
        self.assertEqual(r["row_count"], 1)

    def test_header_only_is_not_a_parse_failure(self):
        p = self._tmp(".csv", "date,transaction_no,symbol\n")
        r = v.inspect_csv(p, "2015-06-01")
        self.assertEqual(r["schema_status"], "HEADER_ONLY")
        self.assertEqual(r["parse_status"], "HEADER_ONLY")
        self.assertEqual(r["row_count"], 0)

    def test_empty_file(self):
        p = self._tmp(".csv", "")
        r = v.inspect_csv(p, "2015-06-01")
        self.assertEqual(r["schema_status"], "EMPTY_FILE")

    def test_wrong_date_rows_flagged(self):
        p = self._tmp(".csv",
                      "date,symbol,open,high,low,close,volume,turnover\n"
                      "2015-06-02,ADBL,1,2,1,2,10,20\n")
        r = v.inspect_csv(p, "2015-06-01")
        self.assertIn("MISMATCH", r["date_identity_status"])

    def test_csv_inspection_uses_the_supplied_hashed_bytes(self):
        p = self._tmp(".csv",
                      "date,symbol,open,high,low,close,volume,turnover\\n"
                      "2015-06-02,ADBL,1,2,1,2,10,20\\n")
        payload = (
            b"date,symbol,open,high,low,close,volume,turnover\\n"
            b"2015-06-01,ADBL,1,2,1,2,10,20\\n"
        )
        r = v.inspect_csv(p, "2015-06-01", raw_bytes=payload)
        self.assertEqual(r["date_identity_status"], "ALL_ROWS_MATCH")
        self.assertEqual(r["parse_status"], "OK")

    def test_gz_csv(self):
        p = self._tmp(".csv.gz",
                      "date,symbol,open,high,low,close,volume,turnover\n"
                      "2015-06-01,ADBL,1,2,1,2,10,20\n")
        r = v.inspect_csv(p, "2015-06-01")
        self.assertEqual(r["format"], "csv")
        self.assertEqual(r["row_count"], 1)

    def _chukul(self, rows, name="2026-07-24.json"):
        original = self._tmp(".json", json.dumps(rows))
        path = original.with_name(name)
        original.rename(path)
        return path

    def _trade(self, **overrides):
        return {"id": 1, "transaction": "2026072401000001", "symbol": "ADBL",
                "quantity": 10, "rate": 100, "amount": 1000, **overrides}

    def test_chukul_bydate_json(self):
        r = v.inspect_json_floorsheet(self._chukul([self._trade()]), "2026-07-24")
        self.assertEqual(r["schema_status"], "FLOORSHEET_TXN_JSON")
        self.assertEqual(r["date_identity_status"], "FILENAME_AND_CONTRACT_DATES_MATCH")
        self.assertEqual((r["row_count"], r["symbol_count"], r["parse_status"]), (1, 1, "OK"))

    def test_chukul_rejects_wrong_or_unrecognized_filename(self):
        for name, reason in (("2026-07-25.json", "FILENAME_DATE_MISMATCH"),
                             ("latest.json", "UNRECOGNIZED_BYDATE_FILENAME")):
            with self.subTest(name=name):
                r = v.inspect_json_floorsheet(self._chukul([self._trade()], name), "2026-07-24")
                self.assertEqual(r["parse_status"], "FAIL:" + reason)

    def test_chukul_rejects_conflicting_transaction_dates(self):
        for trade in (self._trade(transaction="2026072501000001"),
                      self._trade(businessDate="2026-07-25")):
            with self.subTest(trade=trade):
                r = v.inspect_json_floorsheet(self._chukul([trade]), "2026-07-24")
                self.assertEqual(r["parse_status"], "FAIL:TRANSACTION_DATE_MISMATCH")

    def test_chukul_rejects_duplicate_contract_even_if_amount_differs(self):
        path = self._chukul([self._trade(), self._trade(amount=2000)])
        r = v.inspect_json_floorsheet(path, "2026-07-24")
        self.assertEqual(r["duplicate_key_count"], 1)
        self.assertEqual(r["parse_status"], "FAIL:DUPLICATE_CONTRACT_ID")

    def test_chukul_rejects_malformed_rows(self):
        for rows in ({"unexpected": [self._trade()]}, [None],
                     [self._trade(symbol=" ")], [self._trade(rate="NaN")],
                     [self._trade(quantity="1.5")]):
            with self.subTest(rows=rows):
                r = v.inspect_json_floorsheet(self._chukul(rows), "2026-07-24")
                self.assertTrue(r["parse_status"].startswith("FAIL:"))

    def test_json_parse_error_fails_closed(self):
        p = self._tmp(".json", "{not json")
        p = p.rename(p.with_name("2026-07-24.json"))
        r = v.inspect_json_floorsheet(p, "2026-07-24")
        self.assertTrue(r["parse_status"].startswith("FAIL"))

    def test_json_decimal_overflow_fails_closed(self):
        payload = ('[{"id":1,"transaction":"2026072401000001","symbol":"ADBL",'
                   '"quantity":1,"rate":1e9999999999999999999,"amount":1}]')
        p = self._tmp(".json", payload)
        p = p.rename(p.with_name("2026-07-24.json"))
        r = v.inspect_json_floorsheet(p, "2026-07-24")
        self.assertEqual(r["parse_status"], "FAIL:JSON_PARSE_ERROR")

    def test_json_inspection_uses_the_supplied_hashed_bytes(self):
        p = self._tmp(".json", "{not json")
        p = p.rename(p.with_name("2026-07-24.json"))
        payload = json.dumps([self._trade()]).encode("utf-8")
        r = v.inspect_json_floorsheet(p, "2026-07-24", raw_bytes=payload)
        self.assertEqual(r["parse_status"], "OK")
        self.assertEqual(r["date_identity_status"], "FILENAME_AND_CONTRACT_DATES_MATCH")


class TestCommittedOutputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dates = list(csv.DictReader(DATE_CSV.open(newline="")))
        cls.paths = list(csv.DictReader(PATH_CSV.open(newline="")))
        cls.summary = json.loads(JSON_OUT.read_text())["summary"]

    def test_denominators_preserved(self):
        ledger = list(csv.DictReader(P301.open(newline="")))
        missing = [r for r in ledger if r["disposition"].startswith("MISSING")]
        self.assertEqual(len(missing), 941)
        self.assertEqual(len(self.dates), 941)
        self.assertEqual({d["date"] for d in self.dates},
                         {r["date"] for r in missing})
        # full P301 denominator unchanged: 3576 = 2635 + 941
        self.assertEqual(len(ledger), 3576)

    def test_no_duplicates(self):
        self.assertEqual(len({d["date"] for d in self.dates}), 941)

    def test_admitted_records_zero_everywhere(self):
        for d in self.dates:
            self.assertEqual(d["admitted_records"], "0")
        self.assertEqual(self.summary["admitted_records"], 0)
        self.assertFalse(self.summary["production_activation"])

    def test_disposition_counts_reconcile(self):
        counts = self.summary["counts"]["by_adjudicated_disposition"]
        self.assertEqual(sum(counts.values()), 941)
        # 909 pre-2015 dates have no authorized staged source
        self.assertEqual(counts.get("NO_AUTHORIZED_RAW_SOURCE_PRE_2015"), 909)
        # 32 post-2015 dates all have located sources
        post = [d for d in self.dates if d["date"] >= "2015-01-01"]
        self.assertEqual(len(post), 32)
        for d in post:
            self.assertNotEqual(d["adjudicated_disposition"],
                                "NO_AUTHORIZED_RAW_SOURCE_PRE_2015")
            self.assertNotEqual(d["adjudicated_disposition"],
                                "SOURCE_PATH_NOT_FOUND")

    def test_no_no_trade_inference(self):
        for d in self.dates:
            self.assertNotIn("NO_TRADE", d["adjudicated_disposition"])
            self.assertNotIn("no_trade", d["reason"].lower().replace("not proof of no-trade", ""))

    def test_header_only_floorsheets_not_counted_as_trading_evidence(self):
        ho = [p for p in self.paths if p["schema_status"] == "HEADER_ONLY"]
        self.assertTrue(ho)
        for p in ho:
            self.assertEqual(p["row_count"], "0")
        # dates with header-only floorsheets must carry the explicit disposition
        ho_dates = {p["date"] for p in ho}
        for d in self.dates:
            if d["date"] in ho_dates:
                self.assertEqual(d["adjudicated_disposition"],
                                 "DAILY_BARS_VERIFIED_FLOORSHEET_HEADER_ONLY")

    def test_found_paths_have_sha256_and_rows_or_explicit_empty(self):
        for p in self.paths:
            if p["found"] == "true":
                self.assertTrue(p["sha256"])
                self.assertTrue(p["bytes"])

    def test_mirror_copies_do_not_inflate_path_counts(self):
        # path ledger may contain >1 row per source_path (one per root);
        # date-level counts must count unique referenced paths only
        for d in self.dates:
            self.assertGreaterEqual(int(d["paths_found"]), 0)
            self.assertLessEqual(int(d["paths_found"]),
                                 int(d["source_path_count"]))


if __name__ == "__main__":
    unittest.main()
