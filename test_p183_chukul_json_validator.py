"""P191 — regression tests for P183 chukul JSON floorsheet validator
and P184 divergence classifier helpers."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import p183_chukul_json_floorsheet as p183  # noqa: E402


def _write(rows):
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump(rows, f)
    f.close()
    return Path(f.name)


def _row(**kw):
    r = {"id": 1, "transaction": "2024010203023413", "symbol": "NABIL",
         "buyer": "1", "seller": "2", "quantity": 10.0, "rate": 100.0,
         "amount": 1000.0}
    r.update(kw)
    return r


class TestChukulValidator(unittest.TestCase):
    def test_valid_file(self):
        p = Path("2024-01-02.json")
        # validate_file uses p.stem as date; craft file in tmp dir
        import p183_chukul_json_floorsheet as m
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "2024-01-02.json"
            fp.write_text(json.dumps([_row()]))
            rec = m.validate_file(fp)
        self.assertFalse(rec["bad_json"])
        self.assertEqual(rec["rows"], 1)
        self.assertEqual(dict(rec["issues"]), {})

    def test_malformed_json(self):
        import p183_chukul_json_floorsheet as m
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "2024-01-02.json"
            fp.write_text("{not json")
            self.assertTrue(m.validate_file(fp)["bad_json"])

    def test_empty_list(self):
        import p183_chukul_json_floorsheet as m
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "2024-01-02.json"
            fp.write_text("[]")
            self.assertTrue(m.validate_file(fp)["empty"])

    def test_duplicate_contract_id(self):
        import p183_chukul_json_floorsheet as m
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "2024-01-02.json"
            fp.write_text(json.dumps([_row(), _row()]))
            rec = m.validate_file(fp)
        self.assertEqual(rec["issues"]["duplicate_contract_id"], 1)

    def test_contract_date_prefix_mismatch(self):
        import p183_chukul_json_floorsheet as m
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "2024-01-02.json"
            fp.write_text(json.dumps([_row(transaction="2024010303023413")]))
            rec = m.validate_file(fp)
        self.assertIn("contract_date_prefix_mismatch", rec["issues"])

    def test_amount_arithmetic_mismatch(self):
        import p183_chukul_json_floorsheet as m
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "2024-01-02.json"
            fp.write_text(json.dumps([_row(amount=9999.0)]))
            rec = m.validate_file(fp)
        self.assertIn("amount_arithmetic_mismatch", rec["issues"])

    def test_nonpositive_quantity(self):
        import p183_chukul_json_floorsheet as m
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "2024-01-02.json"
            fp.write_text(json.dumps([_row(quantity=0)]))
            rec = m.validate_file(fp)
        self.assertIn("nonpositive_value", rec["issues"])

    def test_missing_broker(self):
        import p183_chukul_json_floorsheet as m
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "2024-01-02.json"
            fp.write_text(json.dumps([_row(buyer="")]))
            rec = m.validate_file(fp)
        self.assertIn("missing_broker", rec["issues"])


if __name__ == "__main__":
    unittest.main()
