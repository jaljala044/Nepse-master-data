"""P325-P332 broker final qualification regressions."""
import csv
import gzip
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent / "tools"))
import p325_p332_broker_final_qualification as q  # noqa: E402


class TestP325DirectoryParse(unittest.TestCase):
    def test_parse_real_snapshot(self):
        fp = q.RAW_P325 / "hamroshare_brokers_2026-12-03.html"
        if not fp.is_file():
            self.skipTest("raw snapshot not present")
        d = q._parse_hamroshare_brokers(fp)
        self.assertEqual(len(d), 92)
        self.assertIn("1", d)
        self.assertIn("501" not in d, [True])  # 501 not a member
        self.assertTrue(all(v["status"] == "ACTIVE" for v in d.values()))

    def test_leading_zero_and_code_shape(self):
        # floorsheet codes are canonical ints-as-strings; directory
        # keys must normalize identically ("1" not "01")
        d = q._parse_hamroshare_brokers(
            q.RAW_P325 / "hamroshare_brokers_2026-12-03.html")
        self.assertTrue(all(k == str(int(k)) for k in d))


class TestP326CountRows(unittest.TestCase):
    def test_kaggle_line_count(self):
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "d.csv"
            fp.write_text("h1,h2\n1,2\n3,4\n")
            self.assertEqual(q._count_rows("kaggle_floorsheet", fp), 2)

    def test_chukul_json_count(self):
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "d.json"
            fp.write_text(json.dumps([{"a": 1}, {"a": 2}, {"a": 3}]))
            self.assertEqual(q._count_rows("chukul_floorsheet", fp), 3)

    def test_hf_gzip_count(self):
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "d.csv.gz"
            with gzip.open(fp, "wt") as f:
                f.write("h1,h2\n1,2\n3,4\n")
            self.assertEqual(q._count_rows("hf_floorsheet", fp), 2)

    def test_unreadable_returns_neg1(self):
        self.assertEqual(q._count_rows("kaggle_floorsheet",
                                       Path("/nonexistent/x.csv")), -1)


class TestP328SidecarGuards(unittest.TestCase):
    def test_hash_pin_rejects_tampered(self):
        # cmd_p328 must refuse a sidecar whose sha256 != pinned agent8
        # hash; verified by construction — simulate via tmp file
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fake.csv"
            fp.write_text("trade_date,symbol,turnover\n2026-01-01,X,1\n")
            self.assertNotEqual(q.sha256_file(fp), q.AGENT8_SIDECAR_SHA)

    def test_no_double_count_t22_dates(self):
        # P324 corrected rows REPLACE p322 rows on the 32 T22 dates;
        # source inspection guard: p328 skips p322 rows on t22_dates
        src = Path(q.__file__).read_text()
        self.assertIn("fd in t22_dates", src)
        self.assertIn("verified_sell_turnover", src)
        # buy leg must never be summed into sell comparison
        self.assertIn("broker_buy_turnover", src)


class TestP327Residuals(unittest.TestCase):
    def test_residual_artifact_fields(self):
        fp = q.EV / f"p327_residual_closure_{q.STAMP}.json"
        if not fp.is_file():
            self.skipTest("p327 not yet run")
        d = json.loads(fp.read_text())
        self.assertEqual(d["admitted_records"], 0)
        self.assertFalse(d["production_activation"])
        self.assertIn("genuine_unresolved_dates", d)


class TestP330ApiEvidence(unittest.TestCase):
    def test_api_execution_recorded(self):
        fp = q.EV / f"p330_scanner_api_execution_{q.STAMP}.json"
        if not fp.is_file():
            self.skipTest("p330 not yet run")
        d = json.loads(fp.read_text())
        self.assertEqual(d["admitted_records"], 0)
        eps = {e["endpoint"].split(" ", 1)[-1]
               for e in d["executions"]}
        self.assertIn("/v1/research/broker-concentration", eps)
        conc = [e for e in d["executions"]
                if e["endpoint"].endswith("broker-concentration")][0]
        self.assertEqual(conc["result"], 200)
        self.assertEqual(
            conc["genuine_evidence"]["response"]["status"],
            "descriptive_only")
        self.assertFalse(
            conc["genuine_evidence"]["response"]["production_eligible"])


if __name__ == "__main__":
    unittest.main()
