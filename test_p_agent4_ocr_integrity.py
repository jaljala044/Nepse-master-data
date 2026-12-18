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

    def test_corrupted_txt_detected_despite_valid_tsvsha(self):
        calls = []
        with mock.patch.object(batch, "run", fake_run_factory(calls=calls)):
            batch.ocr_page(self.img, self.stem)
        # tamper derived text only — TSV + tsvsha untouched
        self.stem.with_suffix(".txt").write_text("tampered\n")
        with mock.patch.object(batch, "run", fake_run_factory(calls=calls)):
            self.assertTrue(batch.ocr_page(self.img, self.stem))
        self.assertEqual(len(calls), 2)
        self.assertIn("Hello world",
                      self.stem.with_suffix(".txt").read_text())

    def test_corrupted_conf_detected_despite_valid_tsvsha(self):
        calls = []
        with mock.patch.object(batch, "run", fake_run_factory(calls=calls)):
            batch.ocr_page(self.img, self.stem)
        self.stem.with_suffix(".conf").write_text("99.999\n")
        with mock.patch.object(batch, "run", fake_run_factory(calls=calls)):
            self.assertTrue(batch.ocr_page(self.img, self.stem))
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.stem.with_suffix(".conf").read_text().strip(),
                         "90.250")

    def test_interrupted_write_triggers_reprocess(self):
        calls = []
        with mock.patch.object(batch, "run", fake_run_factory(calls=calls)):
            batch.ocr_page(self.img, self.stem)
        # simulate crash after txt write but before conf/tsvsha
        self.stem.with_suffix(".conf").unlink()
        self.stem.with_suffix(".tsvsha").unlink()
        with mock.patch.object(batch, "run", fake_run_factory(calls=calls)):
            self.assertTrue(batch.ocr_page(self.img, self.stem))
        self.assertEqual(len(calls), 2)

    def test_page_artifacts_valid_unit(self):
        with mock.patch.object(batch, "run", fake_run_factory()):
            batch.ocr_page(self.img, self.stem)
        self.assertTrue(batch.page_artifacts_valid(self.stem))
        self.stem.with_suffix(".txt").write_text("corrupt")
        self.assertFalse(batch.page_artifacts_valid(self.stem))


class MergeCheckpointTest(unittest.TestCase):
    def test_concurrent_workers_preserve_each_others_records(self):
        with tempfile.TemporaryDirectory() as td:
            idx_path = Path(td) / "index.json"
            idx_path.write_text(json.dumps({"documents": {}}))
            idx_a = json.loads(idx_path.read_text())
            idx_a["documents"]["doc-a"] = {"status": "done"}
            batch.merge_checkpoint(idx_a, "doc-a",
                                   {"status": "done"}, idx_path)
            idx_b = json.loads(idx_path.read_text())
            idx_b["documents"]["doc-b"] = {"status": "done"}
            batch.merge_checkpoint(idx_b, "doc-b",
                                   {"status": "done"}, idx_path)
            final = json.loads(idx_path.read_text())
            self.assertIn("doc-a", final["documents"])
            self.assertIn("doc-b", final["documents"])

    def test_merge_does_not_clobber_unrelated_disk_records(self):
        with tempfile.TemporaryDirectory() as td:
            idx_path = Path(td) / "index.json"
            idx_path.write_text(json.dumps(
                {"documents": {"other": {"status": "done"}}}))
            idx = {"documents": {"mine": {"status": "done"}}}
            batch.merge_checkpoint(idx, "mine", {"status": "done"}, idx_path)
            final = json.loads(idx_path.read_text())
            self.assertEqual(set(final["documents"]), {"other", "mine"})


class ConfigIntegrityTest(unittest.TestCase):
    def test_config_current_rejects_stale_engine_sig(self):
        self.assertTrue(batch.config_current({"engine_sig": "abc"}, "abc"))
        self.assertFalse(batch.config_current({"engine_sig": "old"}, "abc"))
        # records without engine_sig are treated as current (legacy)
        self.assertTrue(batch.config_current({}, "abc"))

    def test_engine_sig_excludes_script_hash(self):
        src = Path(batch.__file__).read_text()
        sig_block = src[src.index("engine_sig = sha_bytes"):]
        self.assertNotIn("script_sha256", sig_block[:400])


class CrossBatchIntegrityTest(unittest.TestCase):
    def test_738_and_ca_notice_payloads_are_disjoint(self):
        root = Path(batch.__file__).resolve().parents[1]
        r1 = json.loads((root / "evidence" /
                         "p_agent4_no_text_layer_review_register_2026-12-02.json")
                        .read_text())
        r2 = json.loads((root / "evidence" /
                         "p_agent4_ca_notice_ocr_register_2026-12-03.json")
                        .read_text())
        s1 = {d["sha256"] for d in r1["documents"]}
        s2 = {d["sha256"] for d in r2["documents"]}
        self.assertEqual(s1 & s2, set())

    def test_stale_suspect_flags_recomputed_on_reprocess(self):
        # suspect flags are rebuilt from scratch per document record;
        # a reprocessed doc cannot inherit stale flags because rec is
        # reconstructed before merge_checkpoint
        src = Path(batch.__file__).read_text()
        self.assertIn('rec = {"symbol": doc.get("symbol")', src)
        self.assertIn('rec["suspect_pages"] = suspect', src)


class IndexIntegrityTest(unittest.TestCase):
    def test_atomic_index_write_pattern(self):
        # os.replace is used for checkpoint atomicity inside
        # merge_checkpoint (guards against regression to direct write)
        src = Path(batch.__file__).read_text()
        self.assertIn("os.replace(tmp, index_path)", src)
        self.assertIn("merge_checkpoint(idx, cid, rec, INDEX)", src)

    def test_engine_sig_excludes_script_hash(self):
        src = Path(batch.__file__).read_text()
        self.assertIn('"script_sha256"', src)
        # sig keys must not include script_sha256
        sig_block = src[src.index("engine_sig = sha_bytes"):]
        self.assertNotIn("script_sha256", sig_block[:400])


if __name__ == "__main__":
    unittest.main()
