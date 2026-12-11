import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent / "tools" / "historical_gap_audit"))

import issue109_floorsheet_bounds as fb


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


FLOOR_CSV = """#,Transact. No.,Symbol,Buyer,Seller,Quantity,Rate,Amount,Date
1,1,AAA,X,Y,10,100.5,1005,2020-01-05
2,2,AAA,X,Y,5,101.0,505,2020-01-05
3,3,BBB,X,Y,2,50,100,2020-01-05
"""


class FloorsheetBoundsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.staging = root / "staging" / "2020"
        self.staging.mkdir(parents=True)
        (self.staging / "2020_01_05_floorsheet.csv").write_text(FLOOR_CSV)
        self.out = root / "out"
        self.keys = root / "keys.csv"
        with self.keys.open("w", newline="") as h:
            w = csv.writer(h)
            w.writerow(["symbol", "security_id", "trade_date", "note"])
            w.writerow(["AAA", "1", "2020-01-05", "x"])
            w.writerow(["ZZZ", "2", "2020-01-05", "no symbol coverage"])
            w.writerow(["AAA", "1", "2020-01-06", "missing date file"])

    def tearDown(self):
        self.tmp.cleanup()

    def test_aggregate(self):
        agg = fb.aggregate_floorsheet(self.staging / "2020_01_05_floorsheet.csv")
        self.assertEqual(agg["AAA"]["volume"], 15)
        self.assertEqual(str(agg["AAA"]["turnover"]), "1510")
        self.assertEqual(str(agg["AAA"]["low"]), "100.5")
        self.assertEqual(str(agg["AAA"]["high"]), "101.0")
        self.assertEqual(agg["AAA"]["n_trades"], 2)

    def test_extract_end_to_end(self):
        report = fb.extract(self.keys, sha256(self.keys),
                            self.staging.parent, self.out)
        self.assertEqual(report["admitted_records"], 0)
        self.assertEqual(report["emitted_rows"], 1)
        obs = list(csv.DictReader((self.out / "floorsheet_observations.csv").open()))
        by_key = {(r["symbol"], r["security_id"], r["trade_date"]): r for r in obs}
        self.assertEqual(by_key[("AAA", "1", "2020-01-05")]["status"], "DERIVED")
        self.assertEqual(by_key[("ZZZ", "2", "2020-01-05")]["status"],
                         "NO_FLOORSHEET_SYMBOL")
        self.assertNotIn(("AAA", "1", "2020-01-06"), by_key)
        self.assertIn("2020-01-06", report["missing_date_files"])
        src = list(csv.DictReader((self.out / "floorsheet_bounds_residual.csv").open()))
        self.assertEqual(len(src), 1)
        self.assertEqual(src[0]["amount"], "1510")
        self.assertEqual(src[0]["volume"], "15")
        man = json.loads((self.out / "floorsheet_bounds_manifest.json").read_text())
        self.assertEqual(man["schema"], "nepse-turnover-input/v1")
        self.assertEqual(man["sources"][0]["sha256"],
                         sha256(self.out / "floorsheet_bounds_residual.csv"))

    def test_hash_mismatch_rejected(self):
        with self.assertRaises(Exception):
            fb.extract(self.keys, "0" * 64, self.staging.parent,
                       self.out / "second")


if __name__ == "__main__":
    unittest.main()
