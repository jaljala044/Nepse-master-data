import csv
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import p301_complete_session_ledger as m


class P301CompleteLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.files = []
        self.classes = []
        self.missing = []
        for date, cls, source in [
            ("2015-01-01", "FILE_ORDER_ONLY", "kaggle"),
            ("2015-01-04", "MIXED_ORDER", "kaggle"),
            ("2015-01-05", "VERIFIED_CHRONOLOGY", "chukul"),
        ]:
            p = self.root / f"{date}.csv"
            p.write_text("symbol,open,close\nTEST,1,1\n")
            self.files.append(p)
            self.classes.append({"date": date, "class": cls, "source": source, "detail": ""})
        self.missing = [
            {"date": "2015-01-06", "classification": "MISSING_RECON_OUTPUT",
             "sources_found": "1", "source_paths": "data/staging/source/2015-01-06.csv"}
        ]
        self.extras = ["2015-01-07"]

    def tearDown(self):
        self.tmp.cleanup()

    def fake_hash(self, path):
        return "sha256:" + Path(path).name

    def test_expected_and_extra_sets_are_disjoint_and_complete(self):
        rows, extras, counts = m.build_rows(
            self.files + [self.root / "2015-01-07.csv"],
            self.classes + [{"date": "2015-01-07", "class": "UNSUPPORTED",
                             "source": "test", "detail": ""}],
            self.missing, self.extras, expected_sessions=4,
            hash_file=self.fake_hash,
        )
        self.assertEqual(counts["expected_sessions"], 4)
        self.assertEqual(counts["tested_expected_sessions"], 3)
        self.assertEqual(counts["missing_reconstruction_sessions"], 1)
        self.assertEqual(counts["extra_reconciliation_dates"], 1)
        self.assertEqual(counts["duplicate_expected_dates"], 0)
        self.assertEqual(counts["overlap_with_extra_dates"], 0)
        self.assertEqual(len({r["date"] for r in rows}), 4)
        self.assertEqual(extras[0]["disposition"], "EXTRA_RECON_DATE")

    def test_preserves_missing_source_without_calling_it_recovered(self):
        rows, _, _ = m.build_rows(
            self.files, self.classes, self.missing, [],
            expected_sessions=4, hash_file=self.fake_hash,
        )
        row = next(r for r in rows if r["date"] == "2015-01-06")
        self.assertEqual(row["disposition"], "MISSING_RECON_OUTPUT")
        self.assertEqual(row["sources_found"], "1")
        self.assertEqual(row["source_paths"], self.missing[0]["source_paths"])
        self.assertEqual(row["evidence_sha256"], "")
        self.assertIn("Not evidence of zero trades", row["reason"])

    def test_duplicate_missing_date_fails_closed(self):
        duplicate = self.missing + [dict(self.missing[0])]
        with self.assertRaisesRegex(ValueError, "duplicate missing-ledger date"):
            m.build_rows(self.files, self.classes, duplicate, [],
                         expected_sessions=4, hash_file=self.fake_hash)

    def test_overlap_between_tested_and_missing_fails_closed(self):
        overlap = self.missing + [{
            "date": "2015-01-01", "classification": "MISSING_RECON_OUTPUT",
            "sources_found": "1", "source_paths": "duplicate.csv"
        }]
        with self.assertRaisesRegex(ValueError, "invalid or duplicate missing-ledger date|both tested and missing"):
            m.build_rows(self.files, self.classes, overlap, [],
                         expected_sessions=4, hash_file=self.fake_hash)

    def test_missing_classification_fails_closed(self):
        bad = [dict(self.missing[0], classification="NO_TRADE")]
        with self.assertRaisesRegex(ValueError, "unexpected missing-ledger classification"):
            m.build_rows(self.files, self.classes, bad, [],
                         expected_sessions=4, hash_file=self.fake_hash)

    def test_extra_date_must_exist_in_p296(self):
        with self.assertRaisesRegex(ValueError, "not all present in P296"):
            m.build_rows(self.files, self.classes, self.missing,
                         ["2015-01-08"], expected_sessions=4,
                         hash_file=self.fake_hash)

    def test_classification_set_must_match_p296(self):
        with self.assertRaisesRegex(ValueError, "classification dates do not match"):
            m.build_rows(self.files, self.classes[:-1], self.missing, [],
                         expected_sessions=4, hash_file=self.fake_hash)


if __name__ == "__main__":
    unittest.main()
