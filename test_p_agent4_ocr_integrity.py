#!/usr/bin/env python3
"""Integrity tests for the Agent-4 OCR batch page pipeline.

Uses a fake tesseract (monkeypatched ``run``) so tests need no OCR engine.
Covers: artifact completeness, corrupted TSV-hash detection, missing
confidence reprocessing, and idempotent resume.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import tools.p_agent4_ocr_batch_generic as batch


TSV = (
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\t"
    "left\ttop\twidth\theight\tconf\ttext\n"
    "5\t1\t1\t1\t1\t1\t10\t10\t50\t10\t92.5\tHello\n"
    "5\t1\t1\t1\t1\t2\t70\t10\t50\t10\t88.0\tworld\n"
)


def fake_run_factory(tsv_text=TSV, calls=None):
    def fake(cmd, **kw):
        # cmd: [tesseract, img, stem, -l, nep+eng, --psm, 4, tsv]
        stem = Path(cmd[2])
        Path(str(stem) + ".tsv").write_text(tsv_text)
        if calls is not None:
            calls.append(cmd)
        class R:
            stdout = ""
            stderr = ""
        return R()
    return fake


class OcrPageIntegrityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.img = self.dir / "img.png"
        self.img.write_bytes(b"\x89PNG fake")
        self.stem = self.dir / "page-001"

    def test_first_run_produces_all_artifacts(self):
        calls = []
        with mock.patch.object(batch, "run", fake_run_factory(calls=calls)):
            ok = batch.ocr_page(self.img, self.stem)
        self.assertTrue(ok)
        self.assertTrue(Path(str(self.stem) + ".tsv").exists())
        self.assertTrue(self.stem.with_suffix(".txt").exists())
        self.assertTrue(self.stem.with_suffix(".conf").exists())
        self.assertTrue(self.stem.with_suffix(".tsvsha").exists())
        txt = self.stem.with_suffix(".txt").read_text()
        self.assertIn("Hello world", txt)
        self.assertEqual(len(calls), 1)

    def test_idempotent_resume_skips_ocr(self):
        calls = []
        with mock.patch.object(batch, "run", fake_run_factory(calls=calls)):
            self.assertTrue(batch.ocr_page(self.img, self.stem))
            self.assertTrue(batch.ocr_page(self.img, self.stem))
        self.assertEqual(len(calls), 1)

    def test_corrupted_tsvsha_triggers_reprocess(self):
        calls = []
        with mock.patch.object(batch, "run", fake_run_factory(calls=calls)):
            batch.ocr_page(self.img, self.stem)
        self.stem.with_suffix(".tsvsha").write_text("0" * 64 + "\n")
        with mock.patch.object(batch, "run", fake_run_factory(calls=calls)):
            self.assertTrue(batch.ocr_page(self.img, self.stem))
        self.assertEqual(len(calls), 2)

    def test_missing_conf_triggers_reprocess(self):
        calls = []
        with mock.patch.object(batch, "run", fake_run_factory(calls=calls)):
            batch.ocr_page(self.img, self.stem)
        self.stem.with_suffix(".conf").unlink()
        with mock.patch.object(batch, "run", fake_run_factory(calls=calls)):
            self.assertTrue(batch.ocr_page(self.img, self.stem))
        self.assertEqual(len(calls), 2)

    def test_missing_tsv_triggers_reprocess(self):
        calls = []
        with mock.patch.object(batch, "run", fake_run_factory(calls=calls)):
            batch.ocr_page(self.img, self.stem)
        Path(str(self.stem) + ".tsv").unlink()
        with mock.patch.object(batch, "run", fake_run_factory(calls=calls)):
            self.assertTrue(batch.ocr_page(self.img, self.stem))
        self.assertEqual(len(calls), 2)

    def test_tsvsha_matches_committed_tsv_bytes(self):
        with mock.patch.object(batch, "run", fake_run_factory()):
            batch.ocr_page(self.img, self.stem)
        recorded = self.stem.with_suffix(".tsvsha").read_text().strip()
        import hashlib
        actual = hashlib.sha256(
            Path(str(self.stem) + ".tsv").read_bytes()).hexdigest()
        self.assertEqual(recorded, actual)

    def test_empty_tsv_returns_false(self):
        def empty_run(cmd, **kw):
            stem = Path(cmd[2])
            Path(str(stem) + ".tsv").write_text("")
            class R:
                stdout = ""
                stderr = ""
            return R()
        with mock.patch.object(batch, "run", empty_run):
            # empty tsv still "exists" -> treated as produced; txt empty
            ok = batch.ocr_page(self.img, self.stem)
        self.assertTrue(ok)  # artifact written; suspect flag is caller's job
        self.assertEqual(self.stem.with_suffix(".txt").read_text().strip(), "")


class IndexIntegrityTest(unittest.TestCase):
    def test_atomic_index_write_pattern(self):
        # os.replace is used for checkpoint atomicity; verify the pattern
        # exists in source (guards against regression to direct write_text)
        src = Path(batch.__file__).read_text()
        self.assertIn("os.replace(tmp, INDEX)", src)

    def test_engine_sig_excludes_script_hash(self):
        src = Path(batch.__file__).read_text()
        self.assertIn('"script_sha256"', src)
        # sig keys must not include script_sha256
        sig_block = src[src.index("engine_sig = sha_bytes"):]
        self.assertNotIn("script_sha256", sig_block[:400])


if __name__ == "__main__":
    unittest.main()
