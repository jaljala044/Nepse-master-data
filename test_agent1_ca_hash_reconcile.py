"""Synthetic-only regression for immutable dual-hash verification."""
import hashlib
from pathlib import Path
import tempfile
import unittest

from tools.agent1_ca_hash_reconcile import EXPECTED, verify_snapshot


class DualVersionHashTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.sample = {"evidence/sample.json": {
            "original": (4, hashlib.sha256(b"old!").hexdigest()),
            "successor": (4, hashlib.sha256(b"new!").hexdigest())}}
        target = self.root / "evidence/sample.json"
        target.parent.mkdir(parents=True)
        self.target = target
        target.write_bytes(b"old!")

    def test_verifies_original_bytes_and_digest(self):
        result = verify_snapshot(self.root, "original", self.sample)
        self.assertEqual(result["evidence/sample.json"]["status"], "MATCH")

    def test_successor_byte_change_requires_matching_successor_manifest(self):
        self.target.write_bytes(b"new!")
        original = verify_snapshot(self.root, "original", self.sample)
        successor = verify_snapshot(self.root, "successor", self.sample)
        self.assertEqual(original["evidence/sample.json"]["status"], "MISMATCH")
        self.assertEqual(successor["evidence/sample.json"]["status"], "MATCH")

    def test_missing_file_blocks(self):
        self.target.unlink()
        self.assertEqual(verify_snapshot(self.root, "original", self.sample)
                         ["evidence/sample.json"]["status"], "BLOCKED_MISSING_OR_UNSAFE")

    def test_symlink_does_not_validate_even_with_correct_target(self):
        original = self.root / "original.json"
        original.write_bytes(b"old!")
        self.target.unlink()
        self.target.symlink_to(original)
        self.assertEqual(verify_snapshot(self.root, "original", self.sample)
                         ["evidence/sample.json"]["status"], "BLOCKED_MISSING_OR_UNSAFE")

    def test_v1_and_v2_expected_hashes_are_distinct(self):
        self.assertEqual(len(EXPECTED), 4)
        for versions in EXPECTED.values():
            self.assertNotEqual(versions["original"][1], versions["successor"][1])
            self.assertEqual(len(versions["original"][1]), 64)
            self.assertEqual(len(versions["successor"][1]), 64)


if __name__ == "__main__":
    unittest.main()
