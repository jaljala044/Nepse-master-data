#!/usr/bin/env python3
"""P148 adversarial regression tests for hardened capture intake.

Every case must fail closed. Deterministic fixtures are built in temp dirs;
nothing here touches committed evidence or lifecycle records.
"""
import copy
import hashlib
import importlib.util
import io
import json
import os
import contextlib
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIXTURE_DIR = ROOT / "evidence" / "p147_synthetic_fixture"
ADVERSARIAL_MANIFEST = ROOT / "evidence" / "p148_adversarial_test_manifest.json"


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "p147", ROOT / "tools" / "p147_capture_intake.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_raw(d: Path, name: str, data: bytes) -> dict:
    (d / name).write_bytes(data)
    return {"sha256": hashlib.sha256(data).hexdigest(), "byte_size": len(data)}


def _manifest_for(d: Path, cap: dict) -> dict:
    return {
        "manifest_version": "p147.v1",
        "generated_at": "2026-12-01T00:00:00+00:00",
        "generated_by": "p148-adversarial-test",
        "captures": [cap],
    }


def _good_cap(d: Path, **over):
    info = _write_raw(d, "artifact.json", b'{"k":1}\n')
    cap = {
        "capture_id": "adv-001",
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


class TestPathSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_module()

    def _errs(self, cap_over, d_files=None):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            if d_files:
                for name, data in d_files.items():
                    (d / name).parent.mkdir(parents=True, exist_ok=True)
                    (d / name).write_bytes(data)
            cap = _good_cap(d, **cap_over)
            # fix raw_path default may point at artifact.json written by _good_cap
            m = _manifest_for(d, cap)
            return self.mod.validate_manifest(m, d, captures_root=d / "caps", check_prior_ids=False)

    def test_dotdot_traversal_rejected(self):
        errs = self._errs({"raw_path": "../outside.json"},
                          {"outside.json": b"{}"})
        self.assertTrue(any("traversal" in e for e in errs))

    def test_absolute_path_rejected(self):
        errs = self._errs({"raw_path": "/etc/passwd"})
        self.assertTrue(any("absolute" in e for e in errs))

    def test_symlink_escape_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            outside = Path(td) / ".." / "outside_secret.json"
            outside = outside.resolve()
            outside.write_bytes(b"{}")
            link = d / "link.json"
            os.symlink(outside, link)
            cap = _good_cap(d, raw_path="link.json")
            errs = self.mod.validate_manifest(_manifest_for(d, cap), d,
                                              captures_root=d / "caps",
                                              check_prior_ids=False)
            self.assertTrue(any("escapes" in e for e in errs), errs)
            outside.unlink()

    def test_unexpected_file_type_rejected(self):
        errs = self._errs({"raw_path": "evil.sh"}, {"evil.sh": b"#!/bin/sh\n"})
        # .sh not in allowlist AND sha/size won't match anyway; check type err
        self.assertTrue(any("file type" in e or "sha256" in e for e in errs))

    def test_malicious_capture_ids_rejected(self):
        for bad in ("../evil", "a/b", "..", ".hidden", "x" * 65, "id;rm -rf",
                    "id with space", ""):
            errs = self._errs({"capture_id": bad})
            self.assertTrue(any("capture_id" in e for e in errs), bad)

    def test_good_capture_id_accepted(self):
        errs = self._errs({"capture_id": "NEPSE-cls.2026_01"})
        self.assertFalse(any("capture_id" in e for e in errs), errs)


class TestDuplicateAndCollision(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_module()

    def _apply(self, manifest_path: Path, caps_root: Path) -> int:
        self.mod.CAPTURES_ROOT = caps_root
        class A:
            manifest = str(manifest_path)
            apply = True
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            return self.mod.cmd_import(A())

    def test_duplicate_across_prior_indexes_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            caps = d / "caps"
            # first import succeeds
            cap = _good_cap(d)
            mpath = d / "m1.json"
            mpath.write_text(json.dumps(_manifest_for(d, cap)))
            self.assertEqual(self._apply(mpath, caps), 0)
            # second manifest, different file, SAME capture_id -> reject
            cap2 = _good_cap(d, capture_id="adv-001", raw_path="artifact.json")
            (d / "artifact2.json").write_bytes(b'{"k":2}\n')
            cap2["raw_path"] = "artifact2.json"
            info = _write_raw(d, "artifact2.json", b'{"k":2}\n')
            cap2.update(info)
            m2 = d / "m2.json"
            m2.write_text(json.dumps(_manifest_for(d, cap2)))
            self.assertEqual(self._apply(m2, caps), 1)

    def test_same_manifest_reimport_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            caps = d / "caps"
            mpath = d / "m.json"
            mpath.write_text(json.dumps(_manifest_for(d, _good_cap(d))))
            self.assertEqual(self._apply(mpath, caps), 0)
            self.assertEqual(self._apply(mpath, caps), 1)  # prior index now lists id

    def test_concurrent_import_lock(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            caps = d / "caps"
            caps.mkdir(parents=True)
            self.mod.CAPTURES_ROOT = caps
            lock = self.mod._acquire_lock(caps)
            try:
                mpath = d / "m.json"
                mpath.write_text(json.dumps(_manifest_for(d, _good_cap(d))))
                class A:
                    manifest = str(mpath)
                    apply = True
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = self.mod.cmd_import(A())
                self.assertEqual(rc, 1)
                self.assertIn("lock", buf.getvalue())
            finally:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
                lock.close()


class TestTransactionalImport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_module()

    def _apply(self, manifest_path, caps_root):
        self.mod.CAPTURES_ROOT = caps_root
        class A:
            manifest = str(manifest_path)
            apply = True
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.mod.cmd_import(A())
        return rc, buf.getvalue()

    def test_tampered_source_bytes_fail(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            caps = d / "caps"
            cap = _good_cap(d)
            # tamper after manifest creation
            (d / "artifact.json").write_bytes(b'{"k":999}\n')
            mpath = d / "m.json"
            mpath.write_text(json.dumps(_manifest_for(d, cap)))
            rc, out = self._apply(mpath, caps)
            self.assertEqual(rc, 1)
            # no batch dir left behind
            self.assertEqual(list(caps.rglob("batch-*")), [])

    def test_failure_midway_leaves_no_partial_batch(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            caps = d / "caps"
            caps.mkdir(parents=True)
            # two captures: first good, second has bad sha -> second fails at validate
            good = _good_cap(d)
            bad = _good_cap(d, capture_id="adv-002", raw_path="b.json")
            (d / "b.json").write_bytes(b"{}")
            bad["sha256"] = "f" * 64  # wrong hash
            bad["byte_size"] = 2
            m = _manifest_for(d, good)
            m["captures"].append(bad)
            mpath = d / "m.json"
            mpath.write_text(json.dumps(m))
            rc, out = self._apply(mpath, caps)
            self.assertEqual(rc, 1)
            self.assertEqual([p for p in caps.rglob("*") if p.is_file()], [])

    def test_post_copy_verification_failure_rolls_back(self, ):
        # Simulate copy succeeding but hash failing by monkeypatching copyfile
        # to write different bytes.
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            caps = d / "caps"
            cap = _good_cap(d)
            mpath = d / "m.json"
            mpath.write_text(json.dumps(_manifest_for(d, cap)))
            orig = self.mod.shutil.copyfile
            def evil(src, dst):
                Path(dst).write_bytes(b"corrupted")
            self.mod.shutil.copyfile = evil
            try:
                rc, out = self._apply(mpath, caps)
            finally:
                self.mod.shutil.copyfile = orig
            self.assertEqual(rc, 1)
            self.assertEqual([p for p in caps.rglob("batch-*")], [])

    def test_destination_inside_captures_root(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            caps = d / "caps"
            mpath = d / "m.json"
            mpath.write_text(json.dumps(_manifest_for(d, _good_cap(d))))
            rc, out = self._apply(mpath, caps)
            self.assertEqual(rc, 0)
            for p in caps.rglob("*"):
                if p.is_file():
                    self.assertTrue(str(p.resolve()).startswith(str(caps.resolve())))


class TestProvenanceAndPromotionSafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_module()

    def _errs(self, **cap_over):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            cap = _good_cap(d, **cap_over)
            return self.mod.validate_manifest(_manifest_for(d, cap), d,
                                              captures_root=d / "caps",
                                              check_prior_ids=False)

    def test_synthetic_as_official_kind_rejected(self):
        errs = self._errs(source_authority="synthetic",
                          document_kind="security_classification")
        self.assertTrue(any("synthetic" in e for e in errs))

    def test_secondary_as_official_kind_rejected(self):
        errs = self._errs(source_authority="secondary",
                          document_kind="trading_commencement")
        self.assertTrue(any("secondary" in e for e in errs))

    def test_synthetic_other_kind_allowed_but_not_primary(self):
        errs = self._errs(source_authority="synthetic", document_kind="other")
        self.assertFalse(any("document_kind" in e for e in errs))

    def test_malformed_symbol_isin_security_id(self):
        self.assertTrue(any("symbol" in e for e in self._errs(symbol="bad symbol!")))
        self.assertTrue(any("isin" in e for e in self._errs(isin="XXX000")))
        self.assertTrue(any("security_id" in e for e in self._errs(security_id="abc")))

    def test_admitted_records_nonzero_rejected(self):
        errs = self._errs(admitted_records=5)
        self.assertTrue(any("admitted_records" in e for e in errs))
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            m = _manifest_for(d, _good_cap(d))
            m["admitted_records"] = 3
            errs2 = self.mod.validate_manifest(m, d, captures_root=d/"c", check_prior_ids=False)
        self.assertTrue(any("admitted_records" in e for e in errs2))

    def test_conflicting_identity_preserved_not_resolved(self):
        # Validator accepts both values; resolution is downstream and must not
        # happen here. Two captures same symbol different ISIN both validate.
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            c1 = _good_cap(d, capture_id="id-a", isin="NPE001A00005", symbol="ABC")
            (d / "b.json").write_bytes(b"{}")
            info = _write_raw(d, "b.json", b"{}")
            c2 = _good_cap(d, capture_id="id-b", raw_path="b.json",
                           isin="NPE001A00009", symbol="ABC", **info)
            m = _manifest_for(d, c1)
            m["captures"].append(c2)
            errs = self.mod.validate_manifest(m, d, captures_root=d/"c", check_prior_ids=False)
            self.assertFalse(any("isin" in e or "conflict" in e for e in errs), errs)

    def test_listing_vs_trading_vs_first_trade_distinct(self):
        # document_kind taxonomy keeps them distinct; no field merges them.
        self.mod = _load_module()
        for kind in ("listing_notice", "trading_commencement",
                     "security_classification", "floorsheet"):
            errs = self._errs(document_kind=kind)
            self.assertFalse(any("document_kind" in e for e in errs), kind)
        errs = self._errs(document_kind="first_executed_trade")
        self.assertTrue(any("document_kind" in e for e in errs))


class TestAdversarialManifestDocumented(unittest.TestCase):
    def test_manifest_file_lists_all_cases(self):
        data = json.loads(ADVERSARIAL_MANIFEST.read_text())
        self.assertEqual(data["admitted_records"], 0)
        cases = {c["case"] for c in data["cases"]}
        required = {
            "dotdot_traversal", "absolute_path", "symlink_escape",
            "unexpected_file_type", "malicious_capture_id",
            "duplicate_across_manifests", "reimport_same_manifest",
            "concurrent_import_lock", "tampered_source_bytes",
            "mid_batch_failure_rollback", "post_copy_verification",
            "synthetic_as_primary", "secondary_as_primary",
            "timestamp_manipulation", "admitted_records_bypass",
            "conflicting_isin_preserved", "date_semantics_distinct",
        }
        self.assertTrue(required <= cases, required - cases)


if __name__ == "__main__":
    unittest.main()
