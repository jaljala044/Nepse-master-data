import argparse
import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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


class VersionedManifestTests(unittest.TestCase):
    def _fixture(self, root):
        out_dir = Path(root) / "versioned"
        out_dir.mkdir()
        archive_root = Path(root) / "archive"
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
             archive_root / "data" / "staging" / "srijan_nepse_data"
             / "daily" / year / f"{date}.csv"),
            ("ca_readiness", p.P248_READINESS),
        ]
        required_roles = {"inventory", "register", "mismatch"}
        entries = [
            {"role": role, "path": str(path),
             "status": "PRESENT" if role in required_roles else "MISSING",
             "sha256": "a" * 64 if role in required_roles else None,
             "bytes": 1 if role in required_roles else None}
            for role, path in expected
        ]
        manifest_map = {(e["role"], e["path"]): e for e in entries}
        source_manifest = p._manifest_payload(manifest_map)
        refs = p._row_source_refs(source_manifest, archive_root, date)
        row = {field: "" for field in p.VERSIONED_OUTPUT_COLUMNS}
        row.update({
            "gap_id": "gap-1", "trade_date": date, "symbol": "ABC",
            "source_manifest_sha256": source_manifest["sha256"],
            "source_manifest_refs": json.dumps(refs, sort_keys=True),
            "field_verdicts": json.dumps([], sort_keys=True),
            "srijan_present": "False",
            "disposition": "UNRESOLVED_INSUFFICIENT_EVIDENCE",
            "reason": "fixture evidence remains unresolved",
            "admitted_records": "0",
        })
        csv_path = out_dir / p.OUT_CSV.name
        with csv_path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(row))
            writer.writeheader()
            writer.writerow(row)
        json_row = {field: "" for field in p.VERSIONED_OUTPUT_COLUMNS}
        json_row.update({
            "gap_id": "gap-1", "trade_date": date, "symbol": "ABC",
            "source_manifest_sha256": source_manifest["sha256"],
            "source_manifest_refs": refs, "field_verdicts": [],
            "srijan_present": False,
            "disposition": "UNRESOLVED_INSUFFICIENT_EVIDENCE",
            "reason": "fixture evidence remains unresolved",
            "admitted_records": 0,
        })
        payload = {
            "summary": {
                "generated_at": "2026-12-17T00:00:00+00:00",
                "archive_root": str(archive_root),
                "consumed_source_manifest": source_manifest,
                "admitted_records": 0,
                "production_activation": False,
            },
            "rows": [json_row],
        }
        json_path = out_dir / p.OUT_JSON.name
        json_path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
        doc_path = out_dir / p.DOC.name
        doc_path.write_text("test report", encoding="utf-8")
        outputs = {}
        for key, path in (("csv", csv_path), ("json", json_path), ("doc", doc_path)):
            outputs[key] = {
                "path": path.name, "sha256": p._sha256(path),
                "bytes": path.stat().st_size,
            }
        completion = {
            "artifact": "p272_ohlcv_conflict_adjudication",
            "manifest_version": 1, "complete": True,
            "run_id": payload["summary"]["generated_at"],
            "source_manifest_sha256": source_manifest["sha256"],
            "outputs": outputs, "admitted_records": 0,
            "production_activation": False,
        }
        (out_dir / p.MANIFEST_NAME).write_text(
            json.dumps(completion, sort_keys=True), encoding="utf-8")
        return out_dir, row, completion

    def test_output_directory_must_be_outside_source_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "archive"
            archive.mkdir()
            with self.assertRaisesRegex(ValueError, "outside source/archive roots"):
                p._safe_output_dir(p.ROOT / "generated-p272", archive)
            with self.assertRaisesRegex(ValueError, "outside source/archive roots"):
                p._safe_output_dir(archive / "generated-p272", archive)
            safe = p._safe_output_dir(Path(tmp) / "new-output", archive)
            self.assertEqual(safe, (Path(tmp) / "new-output").resolve())

    def test_existing_output_directory_is_never_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "archive"
            archive.mkdir()
            output = Path(tmp) / "already-there"
            output.mkdir()
            with self.assertRaises(FileExistsError):
                p._safe_output_dir(output, archive)

    def test_non_object_completion_manifest_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "versioned"
            out_dir.mkdir()
            (out_dir / p.MANIFEST_NAME).write_text("[]", encoding="utf-8")
            problems = p._validate_versioned_output(out_dir, [])
            self.assertTrue(any("must be a JSON object" in x for x in problems))

    def test_incomplete_versioned_directory_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "interrupted"
            out_dir.mkdir()
            (out_dir / p.OUT_CSV.name).write_text("gap_id\n", encoding="utf-8")
            problems = p._validate_versioned_output(out_dir, [])
            self.assertTrue(any("missing completion manifest" in x for x in problems))

    def test_valid_missing_source_refs_with_null_hashes_are_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir, row, _ = self._fixture(tmp)
            csv_rows = [row]
            self.assertEqual(p._validate_versioned_output(out_dir, csv_rows), [])

    def test_required_producer_inputs_must_be_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir, row, completion = self._fixture(tmp)
            json_path = out_dir / p.OUT_JSON.name
            payload = json.loads(json_path.read_text(encoding="utf-8"))
            archive_root = Path(payload["summary"]["archive_root"])
            manifest = payload["summary"]["consumed_source_manifest"]
            inventory = next(e for e in manifest["entries"]
                             if e["role"] == "inventory")
            inventory.update({"status": "MISSING", "sha256": None, "bytes": None})
            manifest_map = {(e["role"], e["path"]): e
                            for e in manifest["entries"]}
            manifest = p._manifest_payload(manifest_map)
            payload["summary"]["consumed_source_manifest"] = manifest
            refs = p._row_source_refs(manifest, archive_root, "2016-01-01")
            payload["rows"][0]["source_manifest_sha256"] = manifest["sha256"]
            payload["rows"][0]["source_manifest_refs"] = refs
            row["source_manifest_sha256"] = manifest["sha256"]
            row["source_manifest_refs"] = json.dumps(refs, sort_keys=True)
            csv_path = out_dir / p.OUT_CSV.name
            with csv_path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(row))
                writer.writeheader()
                writer.writerow(row)
            json_path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
            completion["source_manifest_sha256"] = manifest["sha256"]
            for key, path in (("csv", csv_path), ("json", json_path)):
                completion["outputs"][key]["sha256"] = p._sha256(path)
                completion["outputs"][key]["bytes"] = path.stat().st_size
            (out_dir / p.MANIFEST_NAME).write_text(
                json.dumps(completion, sort_keys=True), encoding="utf-8")
            problems = p._validate_versioned_output(out_dir, [row])
            self.assertTrue(any(
                "required producer source role" in problem
                and "inventory" in problem for problem in problems))

    def test_row_reference_must_match_manifest_not_only_role_presence(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir, row, completion = self._fixture(tmp)
            csv_path = out_dir / p.OUT_CSV.name
            bad_refs = json.loads(row["source_manifest_refs"])
            bad_refs[0]["path"] = "/wrong/other-date.csv"
            row["source_manifest_refs"] = json.dumps(bad_refs, sort_keys=True)
            with csv_path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(row))
                writer.writeheader()
                writer.writerow(row)
            completion["outputs"]["csv"]["sha256"] = p._sha256(csv_path)
            completion["outputs"]["csv"]["bytes"] = csv_path.stat().st_size
            (out_dir / p.MANIFEST_NAME).write_text(
                json.dumps(completion, sort_keys=True), encoding="utf-8")
            problems = p._validate_versioned_output(out_dir, [row])
            self.assertTrue(any("row source refs do not match manifest" in x
                                for x in problems))

    def test_consumed_source_manifest_digest_is_recomputed(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir, row, completion = self._fixture(tmp)
            json_path = out_dir / p.OUT_JSON.name
            payload = json.loads(json_path.read_text())
            payload["summary"]["consumed_source_manifest"]["sha256"] = "0" * 64
            json_path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
            completion["outputs"]["json"]["sha256"] = p._sha256(json_path)
            completion["outputs"]["json"]["bytes"] = json_path.stat().st_size
            completion["source_manifest_sha256"] = "0" * 64
            (out_dir / p.MANIFEST_NAME).write_text(
                json.dumps(completion, sort_keys=True), encoding="utf-8")
            problems = p._validate_versioned_output(out_dir, [row])
            self.assertTrue(any("manifest digest/content mismatch" in x
                                for x in problems))

    def test_historical_default_validation_needs_no_manifest_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "historical.csv"
            fields = ["gap_id", "disposition", "admitted_records", "reason",
                      "p240_evidence", "recon_evidence", "control_evidence"]
            with path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader()
                for i in range(1352):
                    writer.writerow({
                        "gap_id": f"gap-{i}",
                        "disposition": p.DISPOSITIONS[0],
                        "admitted_records": "0",
                        "reason": "legacy reason",
                        "p240_evidence": "p240.csv",
                        "recon_evidence": "recon.csv",
                        "control_evidence": "control.csv",
                    })
            with patch.object(p, "OUT_CSV", path):
                self.assertEqual(p.cmd_validate(argparse.Namespace(output_dir=None)), 0)

    def _rewrite_json_and_completion(self, out_dir, payload, completion):
        json_path = out_dir / p.OUT_JSON.name
        json_path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
        completion["outputs"]["json"]["sha256"] = p._sha256(json_path)
        completion["outputs"]["json"]["bytes"] = json_path.stat().st_size
        (out_dir / p.MANIFEST_NAME).write_text(
            json.dumps(completion, sort_keys=True), encoding="utf-8")

    def test_manifest_integer_fields_reject_booleans(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir, row, completion = self._fixture(tmp)
            completion["manifest_version"] = True
            completion["admitted_records"] = False
            completion["outputs"]["csv"]["bytes"] = True
            (out_dir / p.MANIFEST_NAME).write_text(
                json.dumps(completion, sort_keys=True), encoding="utf-8")
            problems = p._validate_versioned_output(out_dir, [row])
            self.assertTrue(any("exact integer 1" in x for x in problems))
            self.assertTrue(any("exact integer zero" in x for x in problems))
            self.assertTrue(any("exact nonnegative integer" in x for x in problems))

    def test_present_source_byte_count_rejects_boolean(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir, row, completion = self._fixture(tmp)
            payload_path = out_dir / p.OUT_JSON.name
            payload = json.loads(payload_path.read_text(encoding="utf-8"))
            manifest = payload["summary"]["consumed_source_manifest"]
            manifest["entries"][0].update({
                "status": "PRESENT", "sha256": "a" * 64, "bytes": True})
            payload_path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
            completion["outputs"]["json"]["sha256"] = p._sha256(payload_path)
            completion["outputs"]["json"]["bytes"] = payload_path.stat().st_size
            (out_dir / p.MANIFEST_NAME).write_text(
                json.dumps(completion, sort_keys=True), encoding="utf-8")
            problems = p._validate_versioned_output(out_dir, [row])
            self.assertTrue(any("invalid PRESENT source manifest entry" in x
                                for x in problems))

    def test_csv_json_semantic_disposition_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir, row, completion = self._fixture(tmp)
            payload_path = out_dir / p.OUT_JSON.name
            payload = json.loads(payload_path.read_text(encoding="utf-8"))
            payload["rows"][0]["disposition"] = "SOURCE_VALUE_DIFFERENCE"
            self._rewrite_json_and_completion(out_dir, payload, completion)
            problems = p._validate_versioned_output(out_dir, [row])
            self.assertTrue(any("CSV/JSON semantic row mismatch" in x
                                for x in problems))

    def test_csv_and_json_cannot_drop_a_schema_column_together(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir, row, completion = self._fixture(tmp)
            removed = "recon_ordering"
            row.pop(removed)
            csv_path = out_dir / p.OUT_CSV.name
            with csv_path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(row))
                writer.writeheader()
                writer.writerow(row)
            payload_path = out_dir / p.OUT_JSON.name
            payload = json.loads(payload_path.read_text(encoding="utf-8"))
            payload["rows"][0].pop(removed)
            payload_path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
            for key, path in (("csv", csv_path), ("json", payload_path)):
                completion["outputs"][key]["sha256"] = p._sha256(path)
                completion["outputs"][key]["bytes"] = path.stat().st_size
            (out_dir / p.MANIFEST_NAME).write_text(
                json.dumps(completion, sort_keys=True), encoding="utf-8")
            problems = p._validate_versioned_output(out_dir, [row])
            self.assertTrue(any("CSV header does not match the complete versioned output column set" in x
                                for x in problems))

    def test_later_json_row_cannot_add_unrecognized_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir, row, completion = self._fixture(tmp)
            second = dict(row, gap_id="gap-2")
            csv_path = out_dir / p.OUT_CSV.name
            with csv_path.open("a", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(row))
                writer.writerow(second)
            payload_path = out_dir / p.OUT_JSON.name
            payload = json.loads(payload_path.read_text(encoding="utf-8"))
            extra = dict(payload["rows"][0], gap_id="gap-2", unexpected_field="bad")
            payload["rows"].append(extra)
            payload_path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
            for key, path in (("csv", csv_path), ("json", payload_path)):
                completion["outputs"][key]["sha256"] = p._sha256(path)
                completion["outputs"][key]["bytes"] = path.stat().st_size
            (out_dir / p.MANIFEST_NAME).write_text(
                json.dumps(completion, sort_keys=True), encoding="utf-8")
            problems = p._validate_versioned_output(out_dir, [row, second])
            self.assertTrue(any("JSON row 1 does not match" in x for x in problems))

    def test_missing_expected_source_manifest_entry_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir, row, completion = self._fixture(tmp)
            payload_path = out_dir / p.OUT_JSON.name
            payload = json.loads(payload_path.read_text(encoding="utf-8"))
            manifest = payload["summary"]["consumed_source_manifest"]
            manifest["entries"] = manifest["entries"][1:]
            self._rewrite_json_and_completion(out_dir, payload, completion)
            problems = p._validate_versioned_output(out_dir, [row])
            self.assertTrue(any("consumed-source manifest is incomplete" in x
                                for x in problems))

    def test_invalid_json_row_identity_and_archive_root_are_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir, row, completion = self._fixture(tmp)
            payload_path = out_dir / p.OUT_JSON.name
            payload = json.loads(payload_path.read_text(encoding="utf-8"))
            payload["rows"][0]["gap_id"] = []
            payload["summary"]["archive_root"] = None
            self._rewrite_json_and_completion(out_dir, payload, completion)
            problems = p._validate_versioned_output(out_dir, [row])
            self.assertTrue(any("invalid gap_id" in x for x in problems))
            self.assertTrue(any("archive_root must be a nonempty string" in x
                                for x in problems))

    def test_invalid_manifest_role_type_is_diagnostic(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir, row, completion = self._fixture(tmp)
            payload_path = out_dir / p.OUT_JSON.name
            payload = json.loads(payload_path.read_text(encoding="utf-8"))
            payload["summary"]["consumed_source_manifest"]["entries"][0]["role"] = []
            self._rewrite_json_and_completion(out_dir, payload, completion)
            problems = p._validate_versioned_output(out_dir, [row])
            self.assertTrue(any("role/path must be nonempty strings" in x
                                for x in problems))

    def test_explicit_empty_output_dir_fails_closed(self):
        self.assertEqual(
            p.cmd_validate(argparse.Namespace(output_dir="")), 2)

    def test_inventory_guards_raise_without_assertions(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(p, "_load_p266", return_value=[{"gap_id": "x"}] * 1351):
                with self.assertRaisesRegex(ValueError, "exactly 1352"):
                    p.cmd_run(argparse.Namespace(
                        archive_root=tmp, output_dir=str(Path(tmp) / "out")))
            with patch.object(p, "_load_p266", return_value=[{"gap_id": "x"}] * 1352):
                with self.assertRaisesRegex(ValueError, "duplicate gap_id"):
                    p.cmd_run(argparse.Namespace(
                        archive_root=tmp, output_dir=str(Path(tmp) / "out")))



if __name__ == "__main__":
    unittest.main()
