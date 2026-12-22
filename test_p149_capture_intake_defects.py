#!/usr/bin/env python3
"""P149 adversarial regressions for capture-intake defects.

Each test reproduces one defect found in the P147/P148 implementation review.
They are intentionally behavior-level: validation must fail closed, import must
preserve complete provenance, and readiness must reflect actual imports.
"""
import hashlib
import importlib.util
import io
import json
import contextlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
FIXTURE_DIR = ROOT / "evidence" / "p147_synthetic_fixture"


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "p147", ROOT / "tools" / "p147_capture_intake.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_raw(d: Path, name: str, data: bytes) -> dict:
    (d / name).write_bytes(data)
    return {"sha256": hashlib.sha256(data).hexdigest(), "byte_size": len(data)}


def _manifest_for(d: Path, cap: dict, **over) -> dict:
    m = {
        "manifest_version": "p147.v1",
        "generated_at": "2026-12-01T00:00:00+00:00",
        "generated_by": "p149-defect-test",
        "captures": [cap],
    }
    m.update(over)
    return m


def _good_cap(d: Path, **over) -> dict:
    info = _write_raw(d, "artifact.json", b'{"k":1}\n')
    cap = {
        "capture_id": "p149-001",
        "source_authority": "official",
        "source_url_or_document_id": "https://nepalstock.com.np/api/example",
        "retrieved_at": "2026-12-01T00:00:00+00:00",
        "capture_environment": "test",
        "content_type": "application/json",
        "raw_path": "artifact.json",
        "parser_version": "none",
        **info,
    }
    cap.update(over)
    return cap


def _validate(mod, manifest, base: Path, caps: Path | None = None):
    return mod.validate_manifest(
        manifest, base,
        captures_root=caps if caps is not None else base / "caps",
        check_prior_ids=True)


class TestValidationDefects(unittest.TestCase):
    def setUp(self):
        self.mod = _load_module()

    def test_defect_01_directory_raw_path_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "adir.json").mkdir()
            cap = _good_cap(d, raw_path="adir.json")
            errs = _validate(self.mod, _manifest_for(d, cap), d)
            self.assertTrue(any("regular file" in e or "not a file" in e for e in errs), errs)

    def test_defect_02_security_id_must_be_positive_canonical(self):
        bad_values = [0, "0", "007", True, 12345678901, "12345678901"]
        for bad in bad_values:
            with tempfile.TemporaryDirectory() as td:
                d = Path(td)
                cap = _good_cap(d, security_id=bad)
                errs = _validate(self.mod, _manifest_for(d, cap), d)
                self.assertTrue(any("security_id" in e for e in errs), (bad, errs))

    def test_defect_03_effective_date_must_be_real_calendar_date(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            cap = _good_cap(d, effective_date="2026-02-30")
            errs = _validate(self.mod, _manifest_for(d, cap), d)
            self.assertTrue(any("effective_date" in e for e in errs), errs)

    def test_defect_04_required_strings_cannot_be_empty(self):
        for field in ("source_url_or_document_id", "parser_version"):
            with tempfile.TemporaryDirectory() as td:
                d = Path(td)
                cap = _good_cap(d, **{field: ""})
                errs = _validate(self.mod, _manifest_for(d, cap), d)
                self.assertTrue(any(field in e for e in errs), (field, errs))

    def test_defect_05_manifest_generated_at_cannot_be_future(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            m = _manifest_for(d, _good_cap(d),
                              generated_at="2999-01-01T00:00:00+00:00")
            errs = _validate(self.mod, m, d)
            self.assertTrue(any("generated_at" in e and "future" in e for e in errs), errs)

    def test_defect_09_malformed_prior_index_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            caps = d / "caps"
            caps.mkdir()
            (caps / "import_index-bad.json").write_text("{not json")
            cap = _good_cap(d)
            errs = _validate(self.mod, _manifest_for(d, cap), d, caps)
            self.assertTrue(any("index" in e.lower() for e in errs), errs)

    def test_defect_10_parsed_path_is_confined(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            outside = Path(td).parent / f"outside_{td.split('/')[-1]}.json"
            outside.write_text("{}")
            try:
                cap = _good_cap(d, parsed_path="../outside.json")
                errs = _validate(self.mod, _manifest_for(d, cap), d)
                self.assertTrue(any("parsed_path" in e or "traversal" in e for e in errs), errs)
            finally:
                outside.unlink(missing_ok=True)


class TestImportAndReadinessDefects(unittest.TestCase):
    def test_defect_06_publish_fallback_cannot_false_succeed(self):
        mod = _load_module()
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            tmp = d / "tmp.bin"
            dest = d / "dest.bin"
            tmp.write_bytes(b"tmp")
            dest.write_bytes(b"old")
            with mock.patch("os.link", side_effect=PermissionError("denied")):
                err = mod._publish_no_clobber(tmp, dest)
            self.assertIsNotNone(err)
            self.assertEqual(dest.read_bytes(), b"old")

    def test_defect_07_import_preserves_manifest_and_full_provenance(self):
        mod = _load_module()
        with tempfile.TemporaryDirectory() as td:
            caps = Path(td) / "caps"
            mod.CAPTURES_ROOT = caps
            mpath = FIXTURE_DIR / "synthetic_manifest.json"
            manifest_bytes = mpath.read_bytes()
            class A:
                manifest = str(mpath)
                apply = True
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod.cmd_import(A())
            self.assertEqual(rc, 0, buf.getvalue())
            idx = next(caps.rglob("import_index-*.json"))
            data = json.loads(idx.read_text())
            self.assertEqual(data.get("manifest_sha256"),
                             hashlib.sha256(manifest_bytes).hexdigest())
            self.assertEqual(data.get("manifest_byte_size"), len(manifest_bytes))
            stored_manifest = Path(data["manifest_stored_path"])
            self.assertTrue(stored_manifest.exists())
            self.assertEqual(stored_manifest.read_bytes(), manifest_bytes)
            self.assertEqual(data.get("manifest_source_path"),
                             str(mpath.relative_to(ROOT)))
            cap = data["captures"][0]
            for field in ("capture_id", "source_authority",
                          "source_url_or_document_id", "retrieved_at",
                          "capture_environment", "content_type", "raw_path",
                          "parser_version", "sha256", "byte_size", "stored_path"):
                self.assertIn(field, cap)
            self.assertEqual(cap["source_authority"], "synthetic")
            self.assertEqual(data["admitted_records"], 0)

    def test_defect_08_readiness_uses_actual_imported_captures(self):
        mod = _load_module()
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            caps = d / "caps"
            caps.mkdir()
            (caps / "import_index-t.json").write_text(json.dumps({
                "admitted_records": 0,
                "captures": [{
                    "capture_id": "cap-adbl", "source_authority": "official",
                    "document_kind": "security_classification", "symbol": "ADBL",
                    "effective_date": "2019-01-03", "stored_path": "x",
                    "sha256": "0" * 64, "byte_size": 1, "admitted_records": 0,
                }],
            }))
            matrix = {
                "admitted_records": 0,
                "symbols": [{
                    "symbol": "ADBL", "cohort": "scanner_unverified_62",
                    "status": "PARTIAL_PRIMARY", "tier": "T",
                    "identity_boundary_case": False,
                    "sparse_or_relisted_review": False,
                    "admitted_records": 0,
                }],
            }
            matrix_path = d / "matrix.json"
            out_path = d / "readiness.json"
            matrix_path.write_text(json.dumps(matrix))
            mod.CAPTURES_ROOT = caps
            mod.MATRIX_JSON = matrix_path
            mod.READINESS_OUT = out_path
            class A:
                pass
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod.cmd_readiness(A())
            self.assertEqual(rc, 0, buf.getvalue())
            row = json.loads(out_path.read_text())["symbols"][0]
            self.assertEqual(row.get("capture_readiness"),
                             "OFFICIAL_CAPTURE_PRESENT_REVIEW")
            self.assertEqual(len(row.get("matched_imported_captures", [])), 1)
            self.assertEqual(row["admitted_records"], 0)


if __name__ == "__main__":
    unittest.main()
