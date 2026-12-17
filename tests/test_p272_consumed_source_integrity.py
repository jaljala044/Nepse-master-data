import hashlib
import tempfile
import unittest
from pathlib import Path
from tools import p272_ohlcv_conflict_adjudication as p


class SourceIntegrityTests(unittest.TestCase):
    def test_exact_parsed_bytes_and_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.csv"
            raw = b"symbol,high\r\nABC,12\r\n"
            path.write_bytes(raw)
            manifest = {}
            token = p._MANIFEST.set(manifest)
            try:
                with p._source_text(path, "control") as stream:
                    path.write_bytes(b"changed")
                    self.assertEqual(stream.read().encode(), raw)
                self.assertEqual(manifest[("control", str(path))]["sha256"],
                                 hashlib.sha256(raw).hexdigest())
                with self.assertRaises(ValueError):
                    p._source_text(path, "control")
                missing = Path(tmp) / "missing.csv"
                self.assertIsNone(p._source_text(missing, "secondary"))
                self.assertEqual(manifest[("secondary", str(missing))]["status"], "MISSING")
                self.assertEqual(p._manifest_payload(manifest),
                                 p._manifest_payload(dict(reversed(list(manifest.items())))))
            finally:
                p._MANIFEST.reset(token)

    def test_missing_values_not_resolved(self):
        key = ("ABC", "2016-01-01")
        for verdict in ("BOTH_MISSING", "MISSING_RECON", "MISSING_CONTROL"):
            status, _ = p._disposition(
                key, {}, {}, ["high"], {"symbol": "ABC"}, {"symbol": "ABC"},
                None, set(), set(), {"ABC": {"symbol": "ABC"}},
                [{"verdict": verdict}], "NOT_READY")
            self.assertEqual(status, "UNRESOLVED_INSUFFICIENT_EVIDENCE")

    def test_each_gap_row_binds_all_consumed_source_refs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            date = "2016-01-01"
            year = date[:4]
            expected = [
                ("inventory", p.P266_CSV),
                ("register", p.P240_CSV),
                ("mismatch", p.P226_CSV),
                ("identity", p.IDENTITY_CSV),
                ("reconstruction", p.RECON_DIR / f"{date}.csv"),
                ("control", p.CONTROL_DIR / f"ohlcv_verified_{year}.csv"),
                ("secondary_annotation",
                 root / "data" / "staging" / "srijan_nepse_data"
                 / "daily" / year / f"{date}.csv"),
                ("ca_readiness", p.P248_READINESS),
            ]
            manifest = {"entries": [
                {"role": role, "path": str(path), "status": "MISSING",
                 "sha256": None, "bytes": None}
                for role, path in expected
            ]}
            refs = p._row_source_refs(manifest, root, date)
            self.assertEqual({entry["role"] for entry in refs},
                             {role for role, _ in expected})
            self.assertTrue(all(entry["path"] and entry["status"]
                                for entry in refs))
            self.assertEqual(len(refs), len(expected))

    def test_nonfinite_numeric(self):
        for value in ("NaN", "Infinity", "-Infinity"):
            self.assertIsNone(p._num(value))
            self.assertFalse(p._eq(value, value))
