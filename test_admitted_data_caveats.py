"""Tests for tools/build_admitted_data_caveats.py using synthetic fixtures."""
import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from tools.build_admitted_data_caveats import main


def _write_inputs(root: Path) -> None:
    ev = root / "evidence"
    ev.mkdir(parents=True)
    (ev / "release_admission_2026-11-29.json").write_text(json.dumps({
        "admitted_tier": "A_VERIFIED_PENDING_RELEASE",
        "keys": [["1", "2025-08-06", "raw"], ["1", "2025-08-11", "raw"],
                 ["2", "2025-01-02", "raw"], ["2", "2025-01-05", "raw"]],
    }))
    with open(ev / "security_identity_lifecycle_master_2026-11-29.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["security_id", "symbol"])
        w.writerow(["1", "AAA"])
        w.writerow(["2", "BBB"])
    with open(ev / "corporate_action_suspect_register_2026-11-29.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "event_date", "prev_admitted_date", "event_tier",
                    "prev_tier", "overnight_return", "price_ratio_bucket",
                    "classification"])
        # weekend prev date -> must resolve to real prior admitted session
        w.writerow(["AAA", "2025-08-11", "2025-08-10", "A_VERIFIED_PENDING_RELEASE",
                    "D_QUARANTINED", "-0.36", "nonstandard", "candidate_unverified"])
        # non-admitted tier -> excluded
        w.writerow(["BBB", "2025-01-05", "2025-01-04", "C_PARTIALLY_VERIFIED_DEVELOPMENT",
                    "C_PARTIALLY_VERIFIED_DEVELOPMENT", "-0.2", "x", "candidate_unverified"])
        # admitted tier but event date not admitted -> unresolved
        w.writerow(["AAA", "2025-08-12", "2025-08-11", "A_VERIFIED_PENDING_RELEASE",
                    "A_VERIFIED_PENDING_RELEASE", "-0.1", "x", "candidate_unverified"])


class CaveatsTest(unittest.TestCase):
    def test_build(self):
        import sys
        from unittest import mock
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_inputs(root)
            with mock.patch.object(sys, "argv", ["x", "--root", td, "--stamp", "2026-11-29"]):
                with redirect_stdout(io.StringIO()):
                    rc = main()
            self.assertEqual(rc, 0)
            out = root / "evidence" / "admitted_data_caveats_2026-11-29.csv"
            rows = list(csv.DictReader(open(out)))
            self.assertEqual(len(rows), 1)
            r = rows[0]
            self.assertEqual(r["symbol"], "AAA")
            self.assertEqual(r["event_date"], "2025-08-11")
            self.assertEqual(r["prev_admitted_session"], "2025-08-06")
            self.assertEqual(r["register_prev_admitted_date"], "2025-08-10")
            self.assertEqual(r["caveat"], "UNVERIFIED_CORPORATE_ACTION_CANDIDATE_RAW_BASIS")
            man = json.loads((root / "evidence" / "admitted_data_caveats_2026-11-29.json").read_text())
            self.assertEqual(man["caveat_count"], 1)
            self.assertEqual(man["unresolved_register_rows"], ["AAA:2025-08-12"])
            self.assertEqual(man["admitted_records"], 0)
            self.assertTrue(man["csv_sha256"])


ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"


class RealEvidencePinTest(unittest.TestCase):
    """Pin the emitted caveats artifact against the committed evidence."""

    @classmethod
    def setUpClass(cls):
        cls.man = json.loads((EV / "admitted_data_caveats_2026-11-29.json").read_text())
        with open(EV / "admitted_data_caveats_2026-11-29.csv", newline="") as f:
            cls.rows = list(csv.DictReader(f))
        adm = json.loads((EV / "release_admission_2026-11-29.json").read_text())
        cls.admitted = {(k[0], k[1]) for k in adm["keys"]}
        cls.sym2sid = {r["symbol"]: r["security_id"] for r in csv.DictReader(
            open(EV / "security_identity_lifecycle_master_2026-11-29.csv"))}

    def test_every_caveat_key_is_admitted(self):
        for r in self.rows:
            sid = self.sym2sid[r["symbol"]]
            self.assertIn((sid, r["event_date"]), self.admitted)
            self.assertIn((sid, r["prev_admitted_session"]), self.admitted)

    def test_counts_and_semantics(self):
        self.assertEqual(self.man["caveat_count"], len(self.rows))
        self.assertEqual(self.man["unresolved_register_rows"], [])
        self.assertEqual(self.man["admitted_records"], 0)
        self.assertTrue(all(r["caveat"] == "UNVERIFIED_CORPORATE_ACTION_CANDIDATE_RAW_BASIS"
                            for r in self.rows))


if __name__ == "__main__":
    unittest.main()
