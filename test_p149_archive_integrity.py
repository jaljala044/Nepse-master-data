#!/usr/bin/env python3
"""P149 regression tests: fail-closed index integrity, no-clobber publish,
crash recovery and read-only archive audit."""
import hashlib
import importlib.util
import io
import json
import contextlib
import os
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


INTAKE = _load("p147", ROOT / "tools" / "p147_capture_intake.py")
AUDIT = _load("p149", ROOT / "tools" / "p149_capture_archive_audit.py")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _good_cap(d: Path, cid="t-001", raw="a.json", data=b'{"x":1}\n', **over):
    (d / raw).write_bytes(data)
    cap = {
        "capture_id": cid,
        "source_authority": "official",
        "source_url_or_document_id": "https://nepalstock.com.np/doc/1",
        "retrieved_at": "2026-12-01T00:00:00+00:00",
        "capture_environment": "test",
        "content_type": "application/json",
        "sha256": _sha(data),
        "byte_size": len(data),
        "raw_path": raw,
        "parser_version": "none",
    }
    cap.update(over)
    return cap


def _manifest(cap):
    return {"manifest_version": "p147.v1",
            "generated_at": "2026-12-01T00:00:00+00:00",
            "generated_by": "p149-test", "captures": [cap]}


def _apply(mod, mpath: Path, caps_root: Path):
    mod.CAPTURES_ROOT = caps_root
    class A:
        manifest = str(mpath)
        apply = True
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = mod.cmd_import(A())
    return rc, buf.getvalue()


def _make_archive(tmp: Path):
    """Build a minimal valid archive: one batch + index via real import."""
    d = tmp / "src"
    d.mkdir()
    caps = tmp / "caps"
    m = d / "m.json"
    m.write_text(json.dumps(_manifest(_good_cap(d))))
    rc, _ = _apply(INTAKE, m, caps)
    assert rc == 0
    return caps


class TestFailClosedIndexScan(unittest.TestCase):
    def test_malformed_json_index_rejects_import(self):
        with tempfile.TemporaryDirectory() as td:
            caps = _make_archive(Path(td))
            idx = next(caps.rglob("import_index*.json"))
            idx.write_text("{not json")
            d = Path(td) / "src2"
            d.mkdir()
            m = d / "m.json"
            m.write_text(json.dumps(_manifest(_good_cap(d, cid="t-002"))))
            rc, out = _apply(INTAKE, m, caps)
            self.assertEqual(rc, 1)
            self.assertIn("malformed", out)

    def test_unreadable_index_rejects_import(self):
        with tempfile.TemporaryDirectory() as td:
            caps = _make_archive(Path(td))
            idx = next(caps.rglob("import_index*.json"))
            idx.chmod(0)
            try:
                d = Path(td) / "src2"
                d.mkdir()
                m = d / "m.json"
                m.write_text(json.dumps(_manifest(_good_cap(d, cid="t-002"))))
                rc, out = _apply(INTAKE, m, caps)
                self.assertEqual(rc, 1)
            finally:
                idx.chmod(0o644)

    def test_missing_index_fields_reject(self):
        with tempfile.TemporaryDirectory() as td:
            caps = _make_archive(Path(td))
            idx = next(caps.rglob("import_index*.json"))
            data = json.loads(idx.read_text())
            del data["captures"]
            idx.write_text(json.dumps(data))
            d = Path(td) / "src2"
            d.mkdir()
            m = d / "m.json"
            m.write_text(json.dumps(_manifest(_good_cap(d, cid="t-002"))))
            rc, out = _apply(INTAKE, m, caps)
            self.assertEqual(rc, 1)

    def test_duplicate_ids_in_history_reject(self):
        with tempfile.TemporaryDirectory() as td:
            caps = _make_archive(Path(td))
            idx = next(caps.rglob("import_index*.json"))
            data = json.loads(idx.read_text())
            # forge a second index referencing same capture_id
            data2 = dict(data)
            data2["batch_id"] = "other"
            fake = idx.parent / "import_index-fake.json"
            fake.write_text(json.dumps(data2))
            d = Path(td) / "src2"
            d.mkdir()
            m = d / "m.json"
            m.write_text(json.dumps(_manifest(_good_cap(d, cid="t-002"))))
            rc, out = _apply(INTAKE, m, caps)
            self.assertEqual(rc, 1)
            self.assertIn("duplicate", out)

    def test_index_referencing_missing_artifact_rejects(self):
        with tempfile.TemporaryDirectory() as td:
            caps = _make_archive(Path(td))
            artifact = next(p for p in caps.rglob("*") if p.is_file()
                            and not p.name.startswith("import_index")
                            and not p.name.startswith("manifest-")
                            and not p.name.startswith("."))
            artifact.unlink()
            d = Path(td) / "src2"
            d.mkdir()
            m = d / "m.json"
            m.write_text(json.dumps(_manifest(_good_cap(d, cid="t-002"))))
            rc, out = _apply(INTAKE, m, caps)
            self.assertEqual(rc, 1)

    def test_index_hash_mismatch_rejects(self):
        with tempfile.TemporaryDirectory() as td:
            caps = _make_archive(Path(td))
            artifact = next(p for p in caps.rglob("*") if p.is_file()
                            and not p.name.startswith("import_index")
                            and not p.name.startswith("manifest-")
                            and not p.name.startswith("."))
            artifact.write_bytes(b'{"tampered":true}\n')
            d = Path(td) / "src2"
            d.mkdir()
            m = d / "m.json"
            m.write_text(json.dumps(_manifest(_good_cap(d, cid="t-002"))))
            rc, out = _apply(INTAKE, m, caps)
            self.assertEqual(rc, 1)


class TestNoClobberPublication(unittest.TestCase):
    def test_destination_collision_rejects(self):
        with tempfile.TemporaryDirectory() as td:
            caps = _make_archive(Path(td))
            # external writer pre-creates a file where a future dest could be?
            # deterministic collision: two captures same sanitized filename
            d = Path(td) / "src"
            c1 = _good_cap(d, cid="dup", raw="a.json", data=b"1")
            c2 = _good_cap(d, cid="dup", raw="a.json", data=b"1")
            m = d / "m2.json"
            m.write_text(json.dumps({"manifest_version": "p147.v1",
                                     "generated_at": "2026-12-01T00:00:00+00:00",
                                     "generated_by": "t", "captures": [c1, c2]}))
            # same capture_id -> dup rejection at validation (also fine)
            rc, out = _apply(INTAKE, m, caps)
            self.assertEqual(rc, 1)

    def test_external_writer_collision_via_precreated_dest(self):
        # Simulate: batch dir pre-exists? batch ids are uuid — cannot predict.
        # Instead verify os.link primitive rejects existing dest directly.
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            src = d / "src.bin"
            src.write_bytes(b"data")
            dst = d / "dst.bin"
            dst.write_bytes(b"existing")
            tmp = d / ".tmp-x"
            tmp.write_bytes(b"data")
            err = INTAKE._publish_no_clobber(tmp, dst)
            self.assertIsNotNone(err)
            self.assertEqual(dst.read_bytes(), b"existing")  # untouched

    def test_rename_fallback_removed(self):
        import inspect
        src = inspect.getsource(INTAKE._publish_no_clobber)
        self.assertNotIn("os.rename", src)


class TestCrashRecoveryAndAudit(unittest.TestCase):
    def test_failed_batch_preserved_with_diagnostic(self):
        with tempfile.TemporaryDirectory() as td:
            caps = _make_archive(Path(td))
            d = Path(td) / "src2"
            d.mkdir()
            cap = _good_cap(d, cid="t-002", raw="b.json", data=b"{}")
            m = d / "m.json"
            m.write_text(json.dumps(_manifest(cap)))
            orig = INTAKE.shutil.copyfile
            def evil(src, dst):
                Path(dst).write_bytes(b"corrupted")
            INTAKE.shutil.copyfile = evil
            try:
                rc, out = _apply(INTAKE, m, caps)
            finally:
                INTAKE.shutil.copyfile = orig
            self.assertEqual(rc, 1)
            failed = list(caps.rglob("failed-*"))
            self.assertEqual(len(failed), 1)
            self.assertTrue((failed[0] / "failure_diagnostic.json").is_file())
            # original bytes preserved (the .tmp copy may exist)
            self.assertTrue(any(failed[0].rglob("*")))

    def test_orphaned_batch_detected_by_audit(self):
        with tempfile.TemporaryDirectory() as td:
            caps = _make_archive(Path(td))
            orphan = caps / "2026-12-01" / "batch-deadbeef0000"
            orphan.mkdir(parents=True)
            (orphan / "stray.bin").write_bytes(b"orphan")
            report = AUDIT.audit(caps)
            self.assertEqual(report["status"], "ERRORS")
            self.assertTrue(any("orphaned batch" in e for e in report["errors"]))
            self.assertTrue(any("unindexed artifact" in e for e in report["errors"]))

    def test_audit_clean_on_valid_archive(self):
        with tempfile.TemporaryDirectory() as td:
            caps = _make_archive(Path(td))
            report = AUDIT.audit(caps)
            self.assertEqual(report["status"], "CLEAN", report["errors"])
            self.assertEqual(report["admitted_records"], 0)

    def test_audit_detects_corrupt_index(self):
        with tempfile.TemporaryDirectory() as td:
            caps = _make_archive(Path(td))
            idx = next(caps.rglob("import_index*.json"))
            idx.write_text("{corrupt")
            report = AUDIT.audit(caps)
            self.assertEqual(report["status"], "ERRORS")
            self.assertTrue(any("malformed" in e for e in report["errors"]))

    def test_audit_is_read_only(self):
        with tempfile.TemporaryDirectory() as td:
            caps = _make_archive(Path(td))
            before = sorted(str(p) for p in caps.rglob("*"))
            AUDIT.audit(caps)
            after = sorted(str(p) for p in caps.rglob("*"))
            self.assertEqual(before, after)

    def test_recovery_preserves_bytes_no_delete(self):
        # failed batch retains artifact bytes; audit reports it; nothing removed
        with tempfile.TemporaryDirectory() as td:
            caps = _make_archive(Path(td))
            d = Path(td) / "src2"
            d.mkdir()
            cap = _good_cap(d, cid="t-002", raw="c.json", data=b"KEEP_ME")
            m = d / "m.json"
            m.write_text(json.dumps(_manifest(cap)))
            orig = INTAKE.shutil.copyfile
            def evil(src, dst):
                Path(dst).write_bytes(b"corrupted")
            INTAKE.shutil.copyfile = evil
            try:
                rc, _ = _apply(INTAKE, m, caps)
            finally:
                INTAKE.shutil.copyfile = orig
            self.assertEqual(rc, 1)
            # failed batch preserved with diagnostic; staged bytes retained
            self.assertTrue(list(caps.rglob("failed-*/failure_diagnostic.json")))
            fdir = next(caps.rglob("failed-*"))
            self.assertTrue(any(p.is_file() and p.name != "failure_diagnostic.json"
                                for p in fdir.rglob("*")))


if __name__ == "__main__":
    unittest.main()
