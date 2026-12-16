import sys
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"tools"))
import p301_complete_session_ledger as m


class P301CompleteLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.files=[]
        self.classes=[]
        for date,cls,source in [
            ("2015-01-01","FILE_ORDER_ONLY","kaggle"),
            ("2015-01-04","MIXED_ORDER","kaggle"),
            ("2015-01-05","VERIFIED_CHRONOLOGY","chukul"),
            ("2015-01-07","UNSUPPORTED","other"),
        ]:
            p=self.root/f"{date}.csv"; p.write_text("symbol,open,close\nTEST,1,1\n")
            self.files.append(p)
            self.classes.append({"date":date,"class":cls,"source":source,"detail":""})
        self.missing=[{"date":"2015-01-06","classification":"MISSING_RECON_OUTPUT",
                       "sources_found":"1","source_paths":"data/staging/source/2015-01-06.csv"}]
        self.extras=["2015-01-07"]

    def tearDown(self): self.tmp.cleanup()

    def build(self,**kw):
        args=dict(p296_paths=self.files,p306_rows=self.classes,missing_rows=self.missing,
                  extra_dates=self.extras,expected_sessions=4,expected_tested=3,
                  expected_missing=1,expected_extras=1,evidence_commit_sha="fixture")
        args.update(kw)
        return m.build_rows(**args)

    def test_exact_denominator_and_extra_separation(self):
        rows,extras,counts=self.build()
        self.assertEqual(counts["expected_sessions"],4)
        self.assertEqual(counts["tested_expected_sessions"],3)
        self.assertEqual(counts["missing_reconstruction_sessions"],1)
        self.assertEqual(counts["extra_reconciliation_dates"],1)
        self.assertEqual(counts["duplicate_expected_dates"],0)
        self.assertEqual(counts["overlap_with_extra_dates"],0)
        self.assertEqual(extras[0]["disposition"],"EXTRA_RECON_DATE")

    def test_missing_source_is_not_recovered_or_no_trade(self):
        rows,_,_=self.build()
        row=next(r for r in rows if r["date"]=="2015-01-06")
        self.assertEqual(row["disposition"],"MISSING_RECON_OUTPUT")
        self.assertEqual(row["sources_found"],"1")
        self.assertEqual(row["evidence_status"],"REFERENCE_ONLY_NOT_REHASHED")
        self.assertIn("not a reconstructed bar",row["reason"])

    def test_duplicate_missing_date_fails_closed(self):
        with self.assertRaisesRegex(ValueError,"invalid or duplicate missing-ledger date"):
            self.build(missing_rows=self.missing+[dict(self.missing[0])])

    def test_tested_missing_overlap_fails_closed(self):
        bad=self.missing+[{"date":"2015-01-01","classification":"MISSING_RECON_OUTPUT",
                           "sources_found":"1","source_paths":"duplicate.csv"}]
        with self.assertRaisesRegex(ValueError,"invalid or duplicate missing-ledger date"):
            self.build(missing_rows=bad)

    def test_wrong_missing_classification_fails_closed(self):
        bad=[dict(self.missing[0],classification="NO_TRADE")]
        with self.assertRaisesRegex(ValueError,"unexpected missing-ledger classification"):
            self.build(missing_rows=bad)

    def test_extra_must_exist_in_p296(self):
        with self.assertRaisesRegex(ValueError,"P297 extra dates"):
            self.build(extra_dates=["2015-01-08"])

    def test_p306_dates_must_match_p296(self):
        with self.assertRaisesRegex(ValueError,"P306 classification dates"):
            self.build(p306_rows=self.classes[:-1])


if __name__=="__main__": unittest.main()
