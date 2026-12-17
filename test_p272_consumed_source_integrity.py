import hashlib
import json
import csv
from types import SimpleNamespace
from unittest.mock import patch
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

    def test_versioned_generation_and_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            date = "2016-01-01"
            # Build manifest from the expected source paths; missing inputs
            # remain explicit and do not certify actual source availability.
            refs = p._row_source_refs({"entries": []}, root, date)
            for entry in refs:
                entry["status"] = "MISSING"
            manifest = p._manifest_payload({(e["role"], e["path"]): e for e in refs})
            row = {"gap_id": "G", "trade_date": date,
                   "source_manifest_sha256": manifest["sha256"],
                   "source_manifest_refs": refs, "disposition": "SOURCE_VALUE_DIFFERENCE",
                   "admitted_records": 0, "reason": "test",
                   "p240_evidence": "a", "recon_evidence": "b", "control_evidence": "c"}
            rows = [{**row, "gap_id": str(i)} for i in range(1352)]
            output = root / p.OUT_CSV.name
            companion = root / p.OUT_JSON.name
            doc = root / p.DOC.name
            marker = root / "completion.json"
            def publish():
                with output.open("w", newline="") as fh:
                    writer = csv.DictWriter(fh, fieldnames=list(row))
                    writer.writeheader()
                    for item in rows:
                        writer.writerow({**item, "source_manifest_refs": json.dumps(
                            item["source_manifest_refs"], sort_keys=True)})
                companion.write_text(json.dumps({"summary": {
                    "archive_root": str(root), "source_root": str(p.ROOT),
                    "admitted_records": 0, "production_activation": False,
                    "consumed_source_manifest": manifest}, "rows": rows}))
                doc.write_text("test report")
                marker.write_text(json.dumps({f.name: p._sha256(f)
                                               for f in (output, companion, doc)}))
            publish()
            args = SimpleNamespace(output_dir=str(root))
            self.assertEqual(p.cmd_validate(args), 0)
            marker.unlink()
            self.assertNotEqual(p.cmd_validate(args), 0)
            publish()
            # Both CSV and JSON agree but the per-date reference is forged.
            rows[0]["source_manifest_refs"] = [dict(e) for e in refs]
            rows[0]["source_manifest_refs"][0]["path"] += ".wrong"
            publish()
            self.assertNotEqual(p.cmd_validate(args), 0)
            # Historical structural validation stays available.
            with output.open("w", newline="") as fh:
                fields = [k for k in row if not k.startswith("source_manifest")]
                writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(rows)
            with patch.object(p, "OUT_CSV", output):
                self.assertEqual(p.cmd_validate(SimpleNamespace(output_dir=None)), 0)
