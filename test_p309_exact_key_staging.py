import csv
import io
import hashlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import p309_exact_key_staging as st


class TestP309ExactKeyStaging(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "data" / "staging").mkdir(parents=True)
        self.recon = self.root / "evidence" / "p213_reconstructed_ohlcv_v2"
        self.recon.mkdir(parents=True)
        self.disposition = self.root / "evidence" / "disposition.csv"
        self.out = self.root / "data" / "staging" / "run"
        self._orig = (st.ROOT, st.RECON_DIR, st.DISPOSITION)
        st.ROOT, st.RECON_DIR, st.DISPOSITION = self.root, self.recon, self.disposition
        self._write_recon()
        self._write_disp([self._disp_row()])
        self.rows = st.load_dispositions(self.disposition)
        self.inputs_patch = patch.object(
            st, "verify_pinned_inputs",
            side_effect=lambda rows: {
                "eligible_rows": st.applicable_rows(rows),
                "input_blob_sha1": {"fixture": "trusted-test-fixture"},
                "raw_tape_sha256": {},
                "p213": {p.stem: {"bytes": p.read_bytes()}
                         for p in self.recon.glob("*.csv")},
            },
        )
        self.inputs_patch.start()

    def tearDown(self):
        self.inputs_patch.stop()
        st.ROOT, st.RECON_DIR, st.DISPOSITION = self._orig
        self.tmp.cleanup()

    def _write_recon(self):
        fields = ["date", "symbol", "low", "volume", "turnover", "txn_count"]
        with (self.recon / "2020-01-01.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows([
                {"date": "2020-01-01", "symbol": "AAA", "low": "1.0",
                 "volume": "10", "turnover": "100.0", "txn_count": "2"},
                {"date": "2020-01-01", "symbol": "BBB", "low": "5.0",
                 "volume": "7", "turnover": "35.0", "txn_count": "1"},
            ])

    def _write_disp(self, rows):
        fields = ["gap_id", "trade_date", "symbol", "field", "recon",
                  "control", "srijan", "socrateai", "legacy_proposal",
                  "candidate_value", "disposition", "status", "admitted_records",
                  "review_note"]
        with self.disposition.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)

    def _disp_row(self, **kw):
        row = {
            "gap_id": "g", "trade_date": "2020-01-01", "symbol": "AAA",
            "field": "low", "recon": "1.0", "control": "2.0", "srijan": "2.0",
            "socrateai": "2.0", "legacy_proposal": "2.0", "candidate_value": "2.0",
            "disposition": "CANDIDATE_CHANGE_TO_CONTROL",
            "status": "NUMERICALLY_VERIFIED", "admitted_records": "0",
            "review_note": "fixture",
        }
        row.update(kw)
        return row

    def test_apply_verify_idempotent_replay_and_rollback(self):
        manifest = st.apply_corrections(self.out, self.rows)
        with (self.out / "2020-01-01.csv").open() as stream:
            staged = list(csv.DictReader(stream))
        self.assertEqual(staged[0]["low"], "2.0")
        self.assertEqual(staged[1]["low"], "5.0")
        self.assertEqual(staged[0]["turnover"], "100.0")
        self.assertEqual(staged[0]["txn_count"], "2")
        self.assertEqual(manifest["admitted_records"], 0)
        self.assertEqual(len(manifest["files"][0]["changed_rows"]), 1)
        self.assertTrue(st.verify(self.out)["ok"])

        first_hash = manifest["files"][0]["output_sha256"]
        published_ino = self.out.stat().st_ino
        replay = st.apply_corrections(self.out, self.rows)
        self.assertEqual(replay["files"][0]["output_sha256"], first_hash)
        # Idempotent replay must return the verified manifest without
        # replacing the published directory instance.
        self.assertEqual(self.out.stat().st_ino, published_ino)
        self.assertTrue(st.verify(self.out)["ok"])

        result = st.rollback(self.out)
        self.assertTrue(result["ok"], result)
        self.assertFalse(self.out.exists())
        capture = Path(result["retained_capture"])
        self.assertTrue(result["physical_cleanup_pending"])
        self.assertTrue(st.verify(capture, _internal=True)["ok"])
        self.assertTrue((self.recon / "2020-01-01.csv").exists())

    def test_verify_detects_output_tampering(self):
        st.apply_corrections(self.out, self.rows)
        with (self.out / "2020-01-01.csv").open("a", encoding="utf-8") as f:
            f.write("tampered\n")
        result = st.verify(self.out)
        self.assertFalse(result["ok"])

    def test_pending_candidate_is_not_staged(self):
        pending = [self._disp_row(status="PENDING_NUMERICAL_ACCEPTANCE",
                                  disposition="CANDIDATE_RETAIN_RECON")]
        self._write_disp(pending)
        rows = st.load_dispositions(self.disposition)
        manifest = st.apply_corrections(self.out, rows)
        self.assertEqual(manifest["files"], [])
        self.assertEqual(list(self.out.iterdir()), [self.out / st.MANIFEST_NAME])

    def test_nested_destination_inside_bundle_rejected(self):
        st.apply_corrections(self.out, self.rows)
        nested = self.out / "child"
        with self.assertRaises(st.StagingError):
            st.apply_corrections(nested, self.rows)
        self.assertTrue(st.verify(self.out)["ok"])

    def _dead_capture(self, name=".run.rollback-99999999-0123456789abcdef"):
        return self.root / "data" / "staging" / name

    def _authorize_capture(self, capture, **overrides):
        info = capture.stat()
        manifest = capture / st.MANIFEST_NAME
        record = {"pid": 99999999, "inode": info.st_ino,
                  "device": info.st_dev,
                  "manifest_sha256": hashlib.sha256(
                      manifest.read_bytes() if manifest.exists() else b"").hexdigest()}
        record.update(overrides)
        marker = capture.with_name(capture.name + ".authorized")
        marker.write_text(json.dumps(record) + "\n", encoding="utf-8")
        return marker

    def test_recover_retains_verified_capture(self):
        st.apply_corrections(self.out, self.rows)
        capture = self._dead_capture()
        self.out.rename(capture)
        self._authorize_capture(capture)
        result = st.recover(capture)
        self.assertTrue(result["ok"], result)
        self.assertTrue(capture.exists())
        self.assertTrue(capture.with_name(capture.name + ".authorized").exists())
        self.assertTrue(result["physical_cleanup_pending"])
        self.assertEqual(result["mode"], "verified_capture_retained")
        self.assertTrue(st.verify(capture, _internal=True)["ok"])

    def test_recover_refuses_capture_without_authorization(self):
        st.apply_corrections(self.out, self.rows)
        capture = self._dead_capture()
        self.out.rename(capture)
        result = st.recover(capture)
        self.assertFalse(result["ok"])
        self.assertIn("not deletion-authorized", result["reason"])
        self.assertTrue((capture / st.MANIFEST_NAME).exists())

    def test_rollback_marker_sync_failure_restores_publication(self):
        st.apply_corrections(self.out, self.rows)
        original = self.out.stat().st_ino
        with patch.object(st.os, "fsync", side_effect=OSError("marker sync failed")):
            result = st.rollback(self.out)
        self.assertFalse(result["ok"], result)
        self.assertIn("marker sync failed", result["reason"])
        self.assertIn("publication restored", result["reason"])
        self.assertEqual(self.out.stat().st_ino, original)
        self.assertTrue(st.verify(self.out)["ok"])
        self.assertEqual(list(self.out.parent.glob(".run.rollback-*")), [])

    def test_rollback_marker_creation_failure_restores_publication(self):
        st.apply_corrections(self.out, self.rows)
        with patch.object(st.tempfile, "mkstemp", side_effect=OSError("marker create failed")):
            result = st.rollback(self.out)
        self.assertFalse(result["ok"], result)
        self.assertIn("marker create failed", result["reason"])
        self.assertTrue(st.verify(self.out)["ok"])

    def test_rollback_marker_failure_preserves_capture_on_restore_collision(self):
        st.apply_corrections(self.out, self.rows)

        def reserve_public_then_fail(*args):
            self.out.mkdir()
            (self.out / "foreign").write_text("keep", encoding="utf-8")
            raise OSError("marker publish failed")

        with patch.object(st, "_write_recovery_authorization",
                          side_effect=reserve_public_then_fail):
            result = st.rollback(self.out)
        self.assertFalse(result["ok"], result)
        captures = list(self.out.parent.glob(".run.rollback-*"))
        self.assertEqual(len(captures), 1)
        self.assertIn(str(captures[0]), result["reason"])
        self.assertIn("marker publish failed", result["reason"])
        self.assertTrue(st.verify(captures[0], _internal=True)["ok"])
        self.assertEqual((self.out / "foreign").read_text(), "keep")

    def test_recover_refuses_mismatched_authorization_fields(self):
        st.apply_corrections(self.out, self.rows)
        capture = self._dead_capture()
        self.out.rename(capture)
        for field, value in (("pid", 99999998), ("inode", -1),
                             ("device", -1), ("manifest_sha256", "0" * 64),
                             ("manifest_sha256", None)):
            with self.subTest(field=field, value=value):
                self._authorize_capture(capture, **{field: value})
                result = st.recover(capture)
                self.assertFalse(result["ok"], result)
                self.assertTrue(st.verify(capture, _internal=True)["ok"])

    def test_recover_refuses_valid_replacement_with_stale_authorization(self):
        st.apply_corrections(self.out, self.rows)
        capture = self._dead_capture()
        self.out.rename(capture)
        self._authorize_capture(capture)
        original = self.root / "original-capture"
        capture.rename(original)
        shutil.copytree(original, capture)
        self.assertTrue(st.verify(capture, _internal=True)["ok"])
        result = st.recover(capture)
        self.assertFalse(result["ok"], result)
        self.assertIn("inode mismatch", result["reason"])
        self.assertTrue((capture / st.MANIFEST_NAME).exists())
        self.assertTrue((original / st.MANIFEST_NAME).exists())

    def test_recover_does_not_unlink_or_rmdir_capture(self):
        st.apply_corrections(self.out, self.rows)
        capture = self._dead_capture()
        self.out.rename(capture)
        marker = self._authorize_capture(capture)
        before = {p.name: p.read_bytes() for p in capture.iterdir()}
        with patch.object(st.os, "unlink") as unlink, patch.object(Path, "rmdir") as rmdir:
            result = st.recover(capture)
        self.assertTrue(result["ok"], result)
        unlink.assert_not_called()
        rmdir.assert_not_called()
        self.assertEqual(before, {p.name: p.read_bytes() for p in capture.iterdir()})
        self.assertTrue(marker.exists())

    def test_recover_preserves_edit_after_final_hash_read(self):
        st.apply_corrections(self.out, self.rows)
        capture = self._dead_capture()
        self.out.rename(capture)
        self._authorize_capture(capture)
        real_read = st._read_regular_at
        def edit_after_read(name, dir_fd=None):
            result = real_read(name, dir_fd)
            if name == "2020-01-01.csv":
                (capture / name).write_bytes(b"new evidence")
            return result
        with patch.object(st, "_read_regular_at", side_effect=edit_after_read):
            result = st.recover(capture)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["physical_cleanup_pending"])
        self.assertEqual((capture / "2020-01-01.csv").read_bytes(), b"new evidence")

    def test_recover_refuses_empty_replacement_before_return(self):
        st.apply_corrections(self.out, self.rows)
        capture = self._dead_capture()
        self.out.rename(capture)
        self._authorize_capture(capture)
        original = self.root / "original-capture"
        real_check = st._require_capture_identity
        calls = 0
        def swap_on_final_check(target, fd):
            nonlocal calls
            calls += 1
            if calls == 3:
                capture.rename(original)
                capture.mkdir()
            return real_check(target, fd)
        with patch.object(st, "_require_capture_identity", side_effect=swap_on_final_check):
            result = st.recover(capture)
        self.assertFalse(result["ok"], result)
        self.assertTrue(capture.is_dir())
        self.assertEqual(list(capture.iterdir()), [])
        self.assertTrue((original / st.MANIFEST_NAME).exists())

    def test_rollback_preserves_capture_replaced_during_authorization(self):
        st.apply_corrections(self.out, self.rows)
        original = self.root / "original-capture"
        real_write = st._write_recovery_authorization
        def swap_after_marker(marker, payload):
            real_write(marker, payload)
            capture = marker.with_name(marker.name.removesuffix(".authorized"))
            capture.rename(original)
            capture.mkdir()
            (capture / "foreign").write_text("keep")
        with patch.object(st, "_write_recovery_authorization", side_effect=swap_after_marker):
            result = st.rollback(self.out)
        self.assertFalse(result["ok"], result)
        self.assertTrue((original / st.MANIFEST_NAME).exists())
        captures = [p for p in self.out.parent.glob(".run.rollback-*") if p.is_dir()]
        self.assertEqual(len(captures), 1)
        self.assertEqual((captures[0] / "foreign").read_text(), "keep")

    def test_rollback_retains_edit_during_authorization(self):
        st.apply_corrections(self.out, self.rows)
        real_write = st._write_recovery_authorization
        def edit_after_marker(marker, payload):
            real_write(marker, payload)
            capture = marker.with_name(marker.name.removesuffix(".authorized"))
            (capture / "2020-01-01.csv").write_bytes(b"new evidence")
        with patch.object(st, "_write_recovery_authorization", side_effect=edit_after_marker):
            result = st.rollback(self.out)
        self.assertFalse(result["ok"], result)
        captures = [p for p in self.out.parent.glob(".run.rollback-*") if p.is_dir()]
        self.assertEqual(len(captures), 1)
        self.assertEqual((captures[0] / "2020-01-01.csv").read_bytes(), b"new evidence")
        self.assertTrue((captures[0] / st.MANIFEST_NAME).exists())

    def test_rollback_long_publication_name(self):
        self.out = self.out.with_name("x" * 200)
        st.apply_corrections(self.out, self.rows)
        with patch.object(st.os, "getpid", return_value=12345):
            result = st.rollback(self.out)
        self.assertTrue(result["ok"], result)
        self.assertTrue(Path(result["retained_capture"]).exists())
        self.assertFalse(self.out.exists())

    def test_rollback_filename_at_filesystem_limit(self):
        limit = os.pathconf(self.out.parent, "PC_NAME_MAX")
        if limit < 80 or limit > 4096:
            self.skipTest("filesystem has no practical component limit")
        for basename in ("x" * limit, "é" * (limit // 2)):
            with self.subTest(basename=basename[:5]):
                target = self.out.with_name(basename)
                st.apply_corrections(target, self.rows)
                self.assertTrue(st.verify(target)["ok"])
                with patch.object(st.os, "getpid", return_value=99999999):
                    result = st.rollback(target)
                self.assertTrue(result["ok"], result)
                capture = Path(result["retained_capture"])
                self.assertFalse(target.exists())
                expected_key = hashlib.sha256(os.fsencode(target.name)).hexdigest()[:16]
                self.assertTrue(capture.name.startswith(
                    f".p309-capture-{expected_key}.rollback-"))
                marker = capture.with_name(capture.name + ".authorized")
                self.assertLessEqual(len(os.fsencode(marker.name)), limit)
                self.assertTrue(marker.is_file())
                recovered = st.recover(capture)
                self.assertTrue(recovered["ok"], recovered)
                self.assertTrue(capture.is_dir())

    def test_recover_refuses_overflow_pid(self):
        temp = self.out.parent / ".p309-exact-key-999999999999-deadbeef"
        temp.mkdir()
        result = st.recover(temp)
        self.assertFalse(result["ok"], result)
        self.assertIn("invalid residue owner pid", result["reason"])
        self.assertTrue(temp.is_dir())

    def test_recover_refuses_live_owner_pid(self):
        import os
        staging = self.root / "data" / "staging"
        temp = staging / f".p309-exact-key-{os.getpid()}-deadbeef"
        temp.mkdir()
        result = st.recover(temp)
        self.assertFalse(result["ok"])
        self.assertIn("alive", result["reason"])
        self.assertTrue(temp.is_dir())

    def test_recover_preserves_unverified_capture(self):
        staging = self.root / "data" / "staging"
        partial = self._dead_capture()
        partial.mkdir()
        (partial / "stray.csv").write_text("x", encoding="utf-8")
        self._authorize_capture(partial)
        result = st.recover(partial)
        self.assertFalse(result["ok"])
        self.assertEqual(result.get("path"), str(partial))
        self.assertTrue((partial / "stray.csv").exists())

    def test_recover_rejects_marker_names_without_dot_prefix(self):
        staging = self.root / "data" / "staging"
        public = staging / "bundle.p309-exact-key-lookalike"
        public.mkdir()
        (public / "keep.csv").write_text("x", encoding="utf-8")
        result = st.recover(public)
        self.assertFalse(result["ok"])
        self.assertTrue((public / "keep.csv").exists())

    def test_recover_capture_inheriting_temp_marker_still_verifies(self):
        staging = self.root / "data" / "staging"
        capture = self._dead_capture(
            ".foo.p309-exact-key-x.rollback-99999999-0123456789abcdef")
        capture.mkdir()
        (capture / "stray.csv").write_text("x", encoding="utf-8")
        self._authorize_capture(capture)
        result = st.recover(capture)
        self.assertFalse(result["ok"])
        self.assertEqual(result.get("mode"), "rollback_capture")
        self.assertTrue((capture / "stray.csv").exists())

    def test_recover_retains_unverified_apply_temp_residue(self):
        temp = self.root / "data" / "staging" / ".p309-exact-key-99999999-deadbeef"
        temp.mkdir()
        (temp / "partial.csv").write_text("x", encoding="utf-8")
        result = st.recover(temp)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["mode"], "unverified_apply_temp_retained")
        self.assertTrue(temp.exists())
        self.assertTrue((temp / "partial.csv").exists())

    def test_recover_rejects_public_path(self):
        result = st.recover(self.out)
        self.assertFalse(result["ok"])

    def test_dot_prefixed_destination_is_rejected(self):
        dot_out = self.root / "data" / "staging" / ".p309-exact-key-abc"
        with self.assertRaises(st.StagingError):
            st.apply_corrections(dot_out, self.rows)
        self.assertFalse(st.verify(dot_out)["ok"])

    def test_symlink_destination_is_rejected(self):
        outside = self.root / "outside"
        outside.mkdir()
        link = self.root / "data" / "staging" / "link"
        link.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(st.StagingError):
            st._safe_out_dir(link)

    def test_existing_empty_destination_is_not_replaced(self):
        self.out.mkdir()
        marker = self.out / "owner-marker"
        marker.write_text("keep", encoding="utf-8")
        with self.assertRaises(st.StagingError):
            st.apply_corrections(self.out, self.rows)
        self.assertEqual(marker.read_text(encoding="utf-8"), "keep")

    def test_bare_empty_destination_is_not_replaced(self):
        # rename(2) would silently replace an empty directory; the publisher
        # must fail closed instead of taking a name it did not reserve.
        self.out.mkdir()
        real_exists = Path.exists

        def fake_exists(path):
            if Path(path) == self.out:
                return False
            return real_exists(path)

        with patch.object(Path, "exists", fake_exists):
            with self.assertRaises(st.StagingError):
                st.apply_corrections(self.out, self.rows)
        self.assertTrue(self.out.is_dir())
        self.assertEqual(list(self.out.iterdir()), [])

    def test_cli_separates_new_publication_from_verified_replay_counts(self):
        import json
        from contextlib import redirect_stdout
        from io import StringIO

        manifest = {
            "files": [{"output": "one.csv", "changed_rows": []}, {"output": "two.csv", "changed_rows": []}],
            "held": 0,
            "admitted_records": 0,
        }
        for action, written, reused in (
            ("published", 2, 0),
            ("reused", 0, 2),
        ):
            with self.subTest(action=action):
                output = StringIO()
                with (
                    patch.object(st, "load_dispositions", return_value=self.rows),
                    patch.object(st, "apply_corrections",
                                 return_value={**manifest, "_publication_action": action,
                                               "_durability_confirmed": True}),
                    patch.object(st.sys, "argv", ["tool", "--out", str(self.out)]),
                    redirect_stdout(output),
                ):
                    self.assertEqual(st.main(), 0)
                result = json.loads(output.getvalue())
                self.assertEqual(result["publication_action"], action)
                self.assertEqual(result["files_written"], written)
                self.assertEqual(result["files_reused"], reused)

    def test_cli_rejects_conflicting_operation_flags(self):
        with patch.object(st.sys, "argv", ["tool", "--verify", "--rollback"]):
            with self.assertRaises(SystemExit):
                st.main()

    def test_newline_publication_name_uses_recoverable_capture_name(self):
        target = self.root / "data" / "staging" / "bad\nname"
        capture = st._rollback_capture_path(target)
        self.assertTrue(st.RESIDUE_CAPTURE_RE.fullmatch(capture.name))
        expected_key = __import__("hashlib").sha256(
            os.fsencode(target.name)).hexdigest()[:16]
        self.assertTrue(capture.name.startswith(f".p309-capture-{expected_key}.rollback-"))

    def test_retry_cannot_withdraw_successor_after_prior_capture(self):
        st.apply_corrections(self.out, self.rows)
        first = st.rollback(self.out)
        self.assertTrue(first["ok"], first)
        original_capture = Path(first["retained_capture"])
        self.assertTrue(original_capture.is_dir())
        # A new publication may occupy the now-vacant public name.
        st.apply_corrections(self.out, self.rows)
        successor_inode = self.out.stat().st_ino
        retry = st.rollback(self.out)
        self.assertFalse(retry["ok"])
        self.assertIn("prior capture for this publication path", retry["reason"])
        self.assertTrue(self.out.is_dir())
        self.assertEqual(self.out.stat().st_ino, successor_inode)
        self.assertTrue(original_capture.is_dir())

    def test_git_blob_sha1_uses_git_nul_header(self):
        path = self.root / "blob.txt"
        path.write_bytes(b"hello\n")
        import hashlib
        expected = hashlib.sha1(b"blob 6\0hello\n").hexdigest()
        self.assertEqual(st.git_blob_sha1(path), expected)

    def test_failed_temp_write_leaves_no_partial_files(self):
        import os
        real_fsync = os.fsync
        calls = {"n": 0}

        def flaky(fd):
            calls["n"] += 1
            if calls["n"] == 1:
                raise OSError("simulated disk failure")
            return real_fsync(fd)

        with patch("os.fsync", flaky):
            with self.assertRaises(OSError):
                st.apply_corrections(self.out, self.rows)
        self.assertFalse(self.out.exists())
        self.assertEqual(list(self.out.parent.glob(".p309-exact-key-*")), [])

    def test_failed_manifest_write_leaves_no_partial_files(self):
        import os
        real_fsync = os.fsync
        calls = {"n": 0}

        def flaky(fd):
            calls["n"] += 1
            # temp csv(1), temp manifest(2) -> fail here
            if calls["n"] == 2:
                raise OSError("simulated disk failure")
            return real_fsync(fd)

        with patch("os.fsync", flaky):
            with self.assertRaises(OSError):
                st.apply_corrections(self.out, self.rows)
        self.assertFalse(self.out.exists())
        self.assertEqual(list(self.out.parent.glob(".p309-exact-key-*")), [])

    def test_directory_sync_failure_prevents_publication(self):
        import os
        real_fsync = os.fsync
        calls = {"n": 0}

        def flaky(fd):
            calls["n"] += 1
            if calls["n"] == 3:  # CSV, manifest, then private directory
                raise OSError("simulated private-directory sync failure")
            return real_fsync(fd)

        with patch("os.fsync", flaky):
            with self.assertRaisesRegex(OSError, "private-directory"):
                st.apply_corrections(self.out, self.rows)
        self.assertFalse(self.out.exists())

    def test_parent_sync_failure_is_reported_after_atomic_publication(self):
        import os
        real_fsync = os.fsync
        calls = {"n": 0}

        def flaky(fd):
            calls["n"] += 1
            if calls["n"] == 4:  # CSV, manifest, private dir, public parent
                raise OSError("simulated parent sync failure")
            return real_fsync(fd)

        with patch("os.fsync", flaky):
            with self.assertRaisesRegex(
                    st.StagingError, "publication is visible.*parent-directory durability"):
                st.apply_corrections(self.out, self.rows)
        # The atomic publication remains intact for inspection/retry; the
        # command must not report success until the parent directory is synced.
        self.assertTrue(self.out.is_dir())
        self.assertTrue(st.verify(self.out)["ok"])

    def test_verified_replay_refuses_unconfirmed_parent_durability(self):
        st.apply_corrections(self.out, self.rows)
        with patch("os.fsync", side_effect=OSError("replay parent sync failure")):
            with self.assertRaisesRegex(
                    st.StagingError, "verified replay exists.*durability could not be confirmed"):
                st.apply_corrections(self.out, self.rows)
        self.assertTrue(self.out.is_dir())
        self.assertTrue(st.verify(self.out)["ok"])

    def test_unsupported_platform_refuses_nonexclusive_rename(self):
        src = self.root / "data" / "staging" / ".source"
        dst = self.root / "data" / "staging" / "destination"
        src.mkdir()
        with patch.object(st.sys, "platform", "win32"):
            with self.assertRaises(OSError):
                st._rename_noreplace(src, dst)
        self.assertTrue(src.is_dir())
        self.assertFalse(dst.exists())

    def test_held_key_ships_unchanged_source_copy(self):
        fields = ["date", "symbol", "low", "volume"]
        with (self.recon / "2016-07-04.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerow({"date": "2016-07-04", "symbol": "NMB", "low": "587.0",
                        "volume": "455"})
        held = self._disp_row(
            gap_id="P266-OHV-2016-07-04-NMB", trade_date="2016-07-04",
            symbol="NMB", field="low", recon="587.0", control="789.0",
            srijan="789.0", socrateai="789.0", legacy_proposal="789.0",
            candidate_value="789.0", disposition="CANDIDATE_RETAIN_RECON",
            status="PENDING_NUMERICAL_ACCEPTANCE")
        self._write_disp(self.rows + [held])
        rows = st.load_dispositions(self.disposition)
        manifest = st.apply_corrections(self.out, rows)
        held_file = self.out / "2016-07-04.csv"
        with held_file.open() as stream:
            staged = list(csv.DictReader(stream))
        self.assertEqual(staged[0]["low"], "587.0")
        held_record = next(f for f in manifest["files"]
                           if f["date"] == "2016-07-04")
        self.assertTrue(held_record["held_only"])
        self.assertEqual(held_record["changed_rows"], [])
        self.assertEqual(held_file.read_bytes(),
                         (self.recon / "2016-07-04.csv").read_bytes())
        self.assertTrue(st.verify(self.out)["ok"])

    def test_rollback_binds_deletion_to_verified_instance(self):
        import os
        st.apply_corrections(self.out, self.rows)
        real_rename = st._rename_noreplace

        def swap_then_rename(src, dst):
            if Path(src) == self.out and ".rollback-" in str(dst):
                # Interleave: after verification, replace the published
                # bundle with a different directory at the same path.
                self.out.rename(self.root / "attacker-captured")
                self.out.mkdir()
                (self.out / "foreign").write_text("x", encoding="utf-8")
            return real_rename(src, dst)

        with patch.object(st, "_rename_noreplace", swap_then_rename):
            result = st.rollback(self.out)
        self.assertFalse(result["ok"], result)
        # The foreign replacement was restored untouched; the verified
        # bundle captured by the "attacker" was never deleted.
        self.assertTrue((self.out / "foreign").exists())
        self.assertTrue((self.root / "attacker-captured"
                          / st.MANIFEST_NAME).exists())

    def test_rollback_reverifies_captured_bytes(self):
        st.apply_corrections(self.out, self.rows)
        real_verify = st.verify
        state = {"tampered": False}

        def verify_then_tamper(path, _internal=False):
            result = real_verify(path, _internal=_internal)
            if result["ok"] and not state["tampered"] \
                    and Path(path) == self.out:
                state["tampered"] = True
                with (self.out / "2020-01-01.csv").open("a",
                                                       encoding="utf-8") as f:
                    f.write("tampered\n")
            return result

        with patch.object(st, "verify", verify_then_tamper):
            result = st.rollback(self.out)
        self.assertFalse(result["ok"], result)
        # The edited bundle was restored, not deleted.
        self.assertTrue((self.out / "2020-01-01.csv").exists())

    def test_non_collision_rename_error_is_not_masked_as_race(self):
        with patch.object(
                st, "_rename_noreplace",
                side_effect=OSError(5, "simulated rename I/O failure")), \
             patch.object(
                st, "verify",
                side_effect=AssertionError("winner verification must not run")):
            with self.assertRaisesRegex(OSError, "simulated rename I/O failure"):
                st.apply_corrections(self.out, self.rows)
        self.assertFalse(self.out.exists())
        self.assertEqual(list(self.out.parent.glob(".p309-exact-key-*")), [])

    def test_concurrent_mkdir_loser_adopts_verified_output(self):
        first = st.apply_corrections(self.out, self.rows)
        real_exists = Path.exists

        def fake_exists(path):
            if Path(path) == self.out:
                return False
            return real_exists(path)

        # Simulate the exists->mkdir race: dir exists but check saw absent.
        with patch.object(Path, "exists", fake_exists):
            second = st.apply_corrections(self.out, self.rows)
        self.assertEqual(second["files"][0]["output_sha256"],
                         first["files"][0]["output_sha256"])
        self.assertTrue(st.verify(self.out)["ok"])

    def test_concurrent_mkdir_loser_fails_closed_on_invalid_dir(self):
        self.out.mkdir()
        (self.out / "foreign-file").write_text("x", encoding="utf-8")
        real_exists = Path.exists

        def fake_exists(path):
            if Path(path) == self.out:
                return False
            return real_exists(path)

        with patch.object(Path, "exists", fake_exists):
            with self.assertRaises(st.StagingError):
                st.apply_corrections(self.out, self.rows)
        self.assertTrue((self.out / "foreign-file").exists())

    def test_pinned_disposition_rows_must_match_pinned_bytes(self):
        self._write_disp([self._disp_row()])
        rows = st.load_dispositions(self.disposition)
        # Keep the caller's original register on disk. The mocked pinned
        # snapshot is deliberately different, so a regression that reopens
        # the path instead of parsing the verified buffer would miss the
        # mismatch and fail this assertion.
        pinned_stream = io.StringIO(newline="")
        fields = list(rows[0])
        writer = csv.DictWriter(pinned_stream, fieldnames=fields)
        writer.writeheader()
        writer.writerow(self._disp_row(candidate_value="9.9"))
        pinned_bytes = pinned_stream.getvalue().encode("utf-8")
        self.assertNotEqual(pinned_bytes, self.disposition.read_bytes())
        self.inputs_patch.stop()
        try:
            with patch.object(st, "_read_pinned_bytes",
                              side_effect=lambda path, pin, label:
                              pinned_bytes if label == "disposition" else b""), \
                 patch.object(st, "P213_BLOB_PINS", {}):
                with self.assertRaisesRegex(
                        st.StagingError,
                        "caller disposition rows differ from pinned disposition file"):
                    st.verify_pinned_inputs(rows)
        finally:
            self.inputs_patch.start()

    def _membership_row(self, key, **kw):
        row = {"trade_date": key[0], "symbol": key[1], "field": key[2],
               "disposition": "CANDIDATE_CHANGE_TO_CONTROL",
               "status": "NUMERICALLY_VERIFIED", "candidate_value": "1"}
        row.update(kw)
        return row

    def test_eligible_membership_requires_exact_named_keys(self):
        allowed = [k for k in st.EXPECTED_KEYS if k != st.HELD_KEY]
        rows = [self._membership_row(k) for k in allowed]
        # Count stays five, but one authorized key is replaced by a stranger.
        rows[0] = self._membership_row(rows[0] and (rows[0]["trade_date"],
                                                    rows[0]["symbol"],
                                                    rows[0]["field"]),
                                       status="PENDING_NUMERICAL_ACCEPTANCE",
                                       disposition="CANDIDATE_RETAIN_RECON")
        fake = ("2020-01-01", "FAKE", "volume")
        rows.append(self._membership_row(fake))
        self.assertEqual(len(st.applicable_rows(rows)), 5)
        with self.assertRaises(st.StagingError):
            st.validate_eligible_membership(rows)

    def test_eligible_membership_accepts_only_authorized_five(self):
        allowed = [k for k in st.EXPECTED_KEYS if k != st.HELD_KEY]
        rows = [self._membership_row(k) for k in allowed]
        rows.append(self._membership_row(st.HELD_KEY,
                                         status="PENDING_NUMERICAL_ACCEPTANCE",
                                         disposition="CANDIDATE_RETAIN_RECON"))
        eligible = st.validate_eligible_membership(rows)
        self.assertEqual({(r["trade_date"], r["symbol"], r["field"])
                          for r in eligible}, set(allowed))

    def test_eligible_membership_rejects_held_key_eligible(self):
        allowed = [k for k in st.EXPECTED_KEYS if k != st.HELD_KEY]
        rows = [self._membership_row(k) for k in allowed]
        rows.append(self._membership_row(st.HELD_KEY))
        with self.assertRaises(st.StagingError):
            st.validate_eligible_membership(rows)

    def test_rename_noreplace_refuses_existing_empty_directory(self):
        staging = self.root / "data" / "staging"
        src = staging / ".p309-exact-key-src"
        dst = staging / "dst"
        src.mkdir()
        dst.mkdir()
        with self.assertRaises(OSError):
            st._rename_noreplace(src, dst)
        self.assertTrue(src.is_dir())
        self.assertEqual(list(dst.iterdir()), [])

    def test_bare_empty_destination_is_not_replaced_without_patch(self):
        self.out.mkdir()
        with self.assertRaises(st.StagingError):
            st.apply_corrections(self.out, self.rows)
        self.assertTrue(self.out.is_dir())
        self.assertEqual(list(self.out.iterdir()), [])

    def test_competing_publishers_one_wins_and_loser_adopts(self):
        import threading
        real_rename = st._rename_noreplace
        real_exists = Path.exists
        barrier = threading.Barrier(2)
        results = []
        errors = []
        lock = threading.Lock()

        def fake_exists(path):
            if Path(path) == self.out:
                return False
            return real_exists(path)

        def synced_rename(src, dst):
            barrier.wait(timeout=5)
            return real_rename(src, dst)

        def publish():
            try:
                manifest = st.apply_corrections(self.out, self.rows)
                with lock:
                    results.append(manifest)
            except Exception as exc:  # pragma: no cover - asserted below
                with lock:
                    errors.append(exc)

        with patch.object(Path, "exists", fake_exists), \
             patch.object(st, "_rename_noreplace", side_effect=synced_rename):
            threads = [threading.Thread(target=publish) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=10)
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 2)
        self.assertTrue(st.verify(self.out)["ok"])
        self.assertEqual(list(self.out.parent.glob(".p309-exact-key-*")), [])

    def test_rollback_refuses_instance_swapped_during_verification(self):
        st.apply_corrections(self.out, self.rows)
        real_verify = st.verify
        state = {"swapped": False}

        def swap_during_verify(path, _internal=False):
            result = real_verify(path, _internal=_internal)
            if result["ok"] and not state["swapped"] and Path(path) == self.out:
                state["swapped"] = True
                self.out.rename(self.root / "captured-old")
                self.out.mkdir()
                (self.out / "foreign").write_text("x", encoding="utf-8")
            return result

        with patch.object(st, "verify", swap_during_verify):
            result = st.rollback(self.out)
        self.assertFalse(result["ok"], result)
        self.assertTrue((self.out / "foreign").exists())
        self.assertTrue((self.root / "captured-old" / st.MANIFEST_NAME).exists())


if __name__ == "__main__":
    unittest.main()
