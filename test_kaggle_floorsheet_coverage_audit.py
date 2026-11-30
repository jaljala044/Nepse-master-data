import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOOL = ROOT / "tools/kaggle_floorsheet_coverage_audit.py"
spec = importlib.util.spec_from_file_location("kg_audit", TOOL)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

EQ = {"AAA", "BBB", "CCC"}


class TestClassifyDate(unittest.TestCase):
    def test_complete_match(self):
        cls, miss, extra, ratio = audit.classify_date(
            {"AAA", "BBB", "CCC", "NON_EQ"}, {"AAA", "BBB", "CCC"}, 1000, 1000, EQ)
        self.assertEqual(cls, "COMPLETE_MATCH")
        self.assertEqual((miss, extra), (0, 0))

    def test_missing_equity_symbol(self):
        cls, miss, extra, _ = audit.classify_date(
            {"AAA", "BBB"}, {"AAA", "BBB", "CCC"}, 500, 1000, EQ)
        self.assertEqual(cls, "SYMBOLS_MISSING")
        self.assertEqual(miss, 1)

    def test_wrong_content_when_many_extra_equities(self):
        extras = {f"X{i}" for i in range(12)}
        cls, miss, extra, _ = audit.classify_date(
            {"AAA"} | extras, {"AAA"}, 500, 500, EQ | extras)
        self.assertEqual(cls, "WRONG_CONTENT")
        self.assertGreater(extra, audit.WRONG_CONTENT_EXTRA)

    def test_small_extra_does_not_trigger_wrong_content(self):
        cls, _, extra, _ = audit.classify_date(
            {"AAA", "BBB", "CCC", "D1"}, {"AAA", "BBB", "CCC"}, 100, 100,
            EQ | {"D1"})
        self.assertNotEqual(cls, "WRONG_CONTENT")
        self.assertEqual(extra, 1)

    def test_rows_undercount_same_symbols(self):
        cls, miss, _, ratio = audit.classify_date(
            {"AAA", "BBB", "CCC"}, {"AAA", "BBB", "CCC"}, 500, 1000, EQ)
        self.assertEqual(cls, "ROWS_UNDERCOUNT")
        self.assertEqual(miss, 0)
        self.assertEqual(ratio, 0.5)

    def test_non_equity_ignored(self):
        # rp has extra non-equity symbols only -> still COMPLETE if rows ok
        cls, miss, extra, _ = audit.classify_date(
            {"AAA", "BBB", "CCC"}, {"AAA", "BBB", "CCC", "WRONG88"}, 1000, 1000, EQ)
        self.assertEqual(cls, "COMPLETE_MATCH")
        self.assertEqual((miss, extra), (0, 0))

    def test_missing_equity_beats_undercount(self):
        cls, _, _, _ = audit.classify_date(
            {"AAA"}, {"AAA", "BBB", "CCC"}, 100, 10000, EQ)
        self.assertEqual(cls, "SYMBOLS_MISSING")


if __name__ == "__main__":
    unittest.main()
