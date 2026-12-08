import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import p306a_consolidated_blockers as register


class RegisterTests(unittest.TestCase):
    def test_periods(self):
        self.assertEqual(register.period("2014-12-31"), "PRE_2015_REFERENCE_ONLY")
        self.assertEqual(register.period("2015-01-01"), "2015_2016")
        self.assertEqual(register.period("2017-01-01"), "2017_PLUS")
        self.assertEqual(register.period("2015-02-30"), "UNKNOWN_DATE")

    def test_no_invented_identity(self):
        rows = [{"trade_date": "2015-01-01", "status": "UNRESOLVED", "symbol": "AAA", "gap_id": "G1"}]
        result = list(register.normalize("gaps", rows, "hash", "commit", "path", "blob", "trade_date", "status", "GAP"))
        self.assertEqual(result[0]["security_id"], "")
        self.assertEqual(result[0]["original_id"], "G1")
        self.assertEqual(result[0]["admission_authorized"], "false")

    def test_admitted_input_rejected(self):
        with self.assertRaisesRegex(ValueError, "unexpected admission"):
            list(register.normalize("gaps", [{"trade_date": "2020-01-01", "status": "PASS", "admitted_records": "1"}], "hash", "commit", "path", "blob", "trade_date", "status", "GAP"))

    def test_excluded_pre2015(self):
        row = {"trade_date": "2014-01-01", "status": "UNRESOLVED"}
        result = next(register.normalize("gaps", [row], "hash", "commit", "path", "blob", "trade_date", "status", "GAP"))
        self.assertEqual(result["review_status"], "EXCLUDED_FROM_RELEASE")

    def test_blob_identity_and_tampering(self):
        data = b"trade_date,status\n2015-01-01,UNRESOLVED\n"
        blob = hashlib.sha1(b"blob " + str(len(data)).encode() + bytes([0]) + data).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "gaps").mkdir()
            path = root / "gaps" / "input.csv"
            path.write_bytes(data)
            with patch.dict(register.SOURCES, {"gaps": ("commit", "input.csv", blob, "trade_date", "status", "GAP")}, clear=True):
                rows, summary = register.build(root)
                self.assertEqual(summary["source_observations"], 1)
                self.assertEqual(summary["admitted_records"], 0)
                self.assertEqual(summary["coverage"], "PARTIAL")
                self.assertEqual(register.build(root), (rows, summary))
                self.assertEqual(path.read_bytes(), data)
                path.write_bytes(data + b"\n")
                with self.assertRaisesRegex(ValueError, "source blob mismatch"):
                    register.build(root)

    def test_malformed_csv(self):
        with self.assertRaises(ValueError):
            register.parse(b"a,a\n1,2\n")
        with self.assertRaises(ValueError):
            register.parse(b"a,b\n1\n")

    def test_preserve_cross_source_evidence(self):
        row = {"trade_date": "2015-01-01", "status": "HOLD", "gap_id": "G1"}
        a = next(register.normalize("gaps", [row], "hash", "commit", "path", "blob", "trade_date", "status", "GAP"))
        b = next(register.normalize("ohlcv", [row], "hash", "commit", "path", "blob", "trade_date", "status", "GAP"))
        self.assertNotEqual(a["evidence_id"], b["evidence_id"])
        self.assertEqual(a["original_id"], b["original_id"])


if __name__ == "__main__":
    unittest.main()
