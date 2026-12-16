"""P267 regression tests — local archive recovery scan.

Covers: date-token generation, filename/content matching (incl. .gz and
alternate date formats), CSV row validation, per-date decision logic
(RECOVERED/PARTIAL/NOT_FOUND/QUARANTINE), and empty-file handling.
"""
import gzip
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import p267_local_archive_recovery_scan as m  # noqa: E402


class TestTokens(unittest.TestCase):
    def test_tokens_cover_filename_formats(self):
        toks = m._tokens("2015-02-18")
        self.assertIn("2015-02-18", toks)
        self.assertIn("2015_02_18", toks)
        self.assertIn("20150218", toks)
        self.assertIn("18/02/2015", toks)
        self.assertIn("2015.02.18", toks)

    def test_name_hits_underscore_and_compact(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "2015_02_18_floorsheet.csv"
            p.write_text("d\n")
            self.assertIn("2015-02-18", m._name_hits(p))
            p2 = Path(td) / "data20150218.csv"
            p2.write_text("d\n")
            self.assertIn("2015-02-18", m._name_hits(p2))
            p3 = Path(td) / "18-02-2015_floorsheet.csv"
            p3.write_text("d\n")
            self.assertIn("2015-02-18", m._name_hits(p3))


class TestContentHits(unittest.TestCase):
    def test_iso_and_alt_formats(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bars.csv"
            p.write_text("x\n2015-02-18,ADBL\n2016/08/08,GBIME\n"
                         "10/08/2016,ADBL\n2016.08.09,GBIME\n")
            hits = m._content_hits(p)
            self.assertIn("2015-02-18", hits)
            self.assertIn("2016-08-08", hits)
            self.assertIn("2016-08-10", hits)
            self.assertIn("2016-08-09", hits)

    def test_gz_content_scan(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "2016-08-08.csv.gz"
            with gzip.open(p, "wt") as fh:
                fh.write("date,symbol\n2016-08-08,ADBL\n")
            hits = m._content_hits(p)
            self.assertIn("2016-08-08", hits)

    def test_compact_format_content(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x.txt"
            p.write_text("session 20161130 done")
            self.assertIn("2016-11-30", m._content_hits(p))

    def test_underscore_content(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x.txt"
            p.write_text("d=2016_08_09 end")
            self.assertIn("2016-08-09", m._content_hits(p))


class TestParseCsv(unittest.TestCase):
    def test_rows_for_date_and_geometry(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.csv"
            p.write_text(
                "date,symbol,open,high,low,close,quantity,rate,amount\n"
                "2015-02-18,ADBL,100,110,90,105,10,100,1000\n"
                "2015-02-18,GBIME,50,60,40,55,5,50,250\n"
                "2015-02-19,ADBL,1,2,1,2,1,1,1\n")
            n, total, syms, ob, ab, ac, dp = m._parse_csv_rows(
                p, "2015-02-18")
            self.assertEqual(n, 2)
            self.assertEqual(total, 3)
            self.assertEqual(syms, {"ADBL", "GBIME"})
            self.assertEqual(ob, 0)
            self.assertEqual(ab, 0)
            self.assertEqual(ac, 2)

    def test_ohlc_geometry_flagged(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.csv"
            p.write_text(
                "date,symbol,open,high,low,close\n"
                "2015-02-18,ADBL,100,90,95,105\n")  # high < low? no:
            # high=90 < open=100 but low=95 -> h(90) < l(95) bad
            # high=90 < low=95 -> invalid geometry
            rows = m._parse_csv_rows(p, "2015-02-18")
            self.assertEqual(rows[0], 1)
            self.assertEqual(rows[3], 1)  # ohlc_bad

    def test_empty_file_zero_rows(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "2016-08-08.csv"
            p.write_text("date,transaction_no,symbol\n")
            rows = m._parse_csv_rows(p, "2016-08-08")
            self.assertEqual(rows[0], 0)
            self.assertEqual(rows[1], 0)

    def test_unambiguous_alternate_date_parse(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "21_02_2016.csv"
            p.write_text("date,symbol,open,high,low,close,quantity,rate,amount,contract_id\n"
                         "21/02/2016,ADBL,100,110,90,105,10,100,1000,1\n")
            rows = m._parse_csv_rows(p, "2016-02-21")
            self.assertEqual(rows[0], 1)

    def test_ambiguous_alternate_date_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "2016-04-05.csv"
            p.write_text("date,symbol,open,high,low,close\n"
                         "05/04/2016,ADBL,100,110,90,105\n")
            rows = m._parse_csv_rows(p, "2016-04-05")
            self.assertEqual(rows[0], -1)

    def test_mixed_valid_and_ambiguous_dates_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "2016-04-05.csv"
            p.write_text("date,symbol,open,high,low,close\n"
                         "2016-04-05,ADBL,100,110,90,105\n"
                         "05/04/2016,GBIME,50,60,40,55\n")
            rows = m._parse_csv_rows(p, "2016-04-05")
            self.assertEqual(rows[0], -1)

    def test_invalid_numeric_arithmetic_is_bad(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.csv"
            p.write_text("date,symbol,open,high,low,close,quantity,rate,amount,contract_id\n"
                         "2015-02-18,ADBL,100,110,90,105,bad,100,1000,1\n")
            rows = m._parse_csv_rows(p, "2015-02-18")
            self.assertEqual(rows[4], 1)
            self.assertEqual(rows[5], 1)

    def test_open_above_high_is_bad_geometry(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.csv"
            p.write_text("date,symbol,open,high,low,close\n"
                         "2015-02-18,ADBL,110,105,90,100\n")
            rows = m._parse_csv_rows(p, "2015-02-18")
            self.assertEqual(rows[3], 1)

    def test_gz_csv_parse(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "d.csv.gz"
            with gzip.open(p, "wt", newline="") as fh:
                fh.write("date,symbol,open,high,low,close\n"
                         "2016-08-08,ADBL,1,2,1,2\n")
            rows = m._parse_csv_rows(p, "2016-08-08")
            self.assertEqual(rows[0], 1)
            self.assertEqual(rows[2], {"ADBL"})


class TestDecide(unittest.TestCase):
    def _cand(self, date, kind, rows, syms=(), **kw):
        c = {"gap_id": m.GAP_ID[date], "date": date, "need": m.NEED[date],
             "kind": kind, "path": "x", "rows_for_date": rows,
             "file_total_rows": 10, "symbols": list(syms),
             "ohlc_geometry_bad": 0 if kind == "ohlcv" else -1,
             "arith_checked": rows if kind == "floorsheet" else -1,
             "arith_bad": 0, "dup_contract_ids": 0}
        c.update(kw)
        return c

    def test_ohlcv_recovered_with_floorsheet_overlap(self):
        d = "2015-02-18"
        cands = [
            self._cand(d, "ohlcv", 151, {"ADBL", "GBIME", "HBL"}),
            self._cand(d, "floorsheet", 2348,
                       {"ADBL", "GBIME", "HBL", "NIBSF1"}),
        ]
        dec, reason = m._decide(d, cands)
        self.assertEqual(dec, "RECOVERED")
        self.assertIn("floorsheet-crosscheck", reason)

    def test_ohlcv_partial_on_low_overlap(self):
        d = "2015-02-18"
        cands = [
            self._cand(d, "ohlcv", 50, {"AAA", "BBB"}),
            self._cand(d, "floorsheet", 2000,
                       {"CCC", "DDD", "EEE", "FFF"}),
        ]
        dec, _ = m._decide(d, cands)
        self.assertEqual(dec, "PARTIAL")

    def test_floorsheet_not_found_when_only_ohlcv(self):
        d = "2016-08-08"
        cands = [self._cand(d, "ohlcv", 64, {"ADBL"})]
        dec, reason = m._decide(d, cands)
        self.assertEqual(dec, "NOT_FOUND")
        self.assertIn("no floorsheet-kind", reason)

    def test_floorsheet_empty_file_not_found(self):
        d = "2016-08-08"
        cands = [
            self._cand(d, "floorsheet", 0, (), file_total_rows=0,
                       name_hit=True),
            self._cand(d, "ohlcv", 64, {"ADBL"}),
        ]
        dec, reason = m._decide(d, cands)
        self.assertEqual(dec, "NOT_FOUND")
        self.assertIn("zero records", reason)

    def test_ohlcv_requires_validated_floorsheet_crosscheck(self):
        d = "2015-02-18"
        cands = [self._cand(d, "ohlcv", 100, {"ADBL"})]
        dec, reason = m._decide(d, cands)
        self.assertEqual(dec, "PARTIAL")
        self.assertIn("no fully validated floorsheet", reason)

    def test_unvalidated_floorsheet_not_used_as_crosscheck(self):
        d = "2015-02-18"
        cands = [
            self._cand(d, "ohlcv", 100, {"ADBL"}),
            self._cand(d, "floorsheet", 10, {"ADBL"}, arith_checked=0),
        ]
        dec, reason = m._decide(d, cands)
        self.assertEqual(dec, "PARTIAL")
        self.assertIn("no fully validated floorsheet", reason)

    def test_floorsheet_crosscheck_requires_symbols_and_valid_geometry(self):
        d = "2015-02-18"
        cands = [
            self._cand(d, "ohlcv", 100, {"ADBL"}),
            self._cand(d, "floorsheet", 10, (), ohlc_geometry_bad=1),
        ]
        dec, reason = m._decide(d, cands)
        self.assertEqual(dec, "PARTIAL")
        self.assertIn("no fully validated floorsheet", reason)

    def test_floorsheet_requires_arithmetic_and_contract_id_validation(self):
        d = "2015-06-01"
        cands = [self._cand(d, "floorsheet", 10, {"ADBL"}, arith_checked=0)]
        dec, reason = m._decide(d, cands)
        self.assertEqual(dec, "PARTIAL")
        self.assertIn("validation is incomplete", reason)

    def test_quarantine_on_geometry_defect(self):
        d = "2015-02-18"
        cands = [self._cand(d, "ohlcv", 10, {"ADBL"},
                            ohlc_geometry_bad=2)]
        dec, _ = m._decide(d, cands)
        self.assertEqual(dec, "QUARANTINE")

    def test_not_found_no_candidates(self):
        dec, _ = m._decide("2016-11-30", [])
        self.assertEqual(dec, "NOT_FOUND")

    def test_unvalidated_partial(self):
        d = "2015-06-01"
        cands = [self._cand(d, "ohlcv", -1, (), file_total_rows=-1)]
        dec, _ = m._decide(d, cands)
        self.assertEqual(dec, "PARTIAL")


if __name__ == "__main__":
    unittest.main()
