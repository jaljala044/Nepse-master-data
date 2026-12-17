"""Check restricted staging rollback, replay and candle separation."""
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import p126_july24_restricted as staging


class TestJuly24Restricted(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.database = Path(tmp.name) / "evidence.sqlite"
        self.trades = [("2026072401000001", "NBBD2085", None, "1", "2", 1, "1133", "1133")]
        self.candles = [
            ("NBBD2085", "1100", "1100", "1100", "1133", 0, json.dumps({})),
        ]

    def test_replay_is_read_only_and_invalid_candle_is_preserved(self):
        self.assertEqual(staging.install(self.database, self.trades, self.candles),
                         "INSTALLED_RESTRICTED_STAGING")
        before = self.database.read_bytes()
        self.assertEqual(staging.install(self.database, self.trades, self.candles),
                         "VERIFIED_REPLAY")
        self.assertEqual(self.database.read_bytes(), before)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("SELECT close FROM published_daily").fetchall(), [("1133",)])
            self.assertEqual(db.execute("SELECT * FROM valid_published_candles").fetchall(), [])

    def test_replay_rejects_valid_candle_view_with_changed_prices(self):
        candles = [
            ("ADBL", "100", "110", "90", "105", 1, json.dumps({})),
        ]
        self.assertEqual(staging.install(self.database, self.trades, candles),
                         "INSTALLED_RESTRICTED_STAGING")
        with closing(sqlite3.connect(self.database)) as db:
            db.execute("DROP VIEW valid_published_candles")
            db.execute("""CREATE VIEW valid_published_candles AS
                SELECT symbol, open, high, low, '999' AS close
                FROM published_daily WHERE valid_geometry=1""")
        with self.assertRaisesRegex(ValueError, "Valid candle view read-back mismatch"):
            staging.install(self.database, self.trades, candles)

    def test_build_uses_private_attempt_directory_and_publishes_atomically(self):
        real_link = staging.os.link
        observed = {}

        def inspect_link(source, destination):
            observed["source"] = Path(source)
            observed["destination"] = Path(destination)
            self.assertNotEqual(observed["source"].parent, self.database.parent)
            self.assertTrue(observed["source"].parent.name.startswith(".evidence.sqlite.attempt-"))
            self.assertTrue(observed["source"].is_file())
            return real_link(source, destination)

        with patch.object(staging.os, "link", side_effect=inspect_link):
            self.assertEqual(staging.install(self.database, self.trades, self.candles),
                             "INSTALLED_RESTRICTED_STAGING")

        self.assertEqual(observed["destination"], self.database)
        self.assertFalse(observed["source"].exists())
        self.assertTrue(self.database.is_file())
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM transactions").fetchone(), (1,))

    def test_no_clobber_publication_preserves_concurrent_destination(self):
        real_link = staging.os.link
        competing_bytes = b"owned by concurrent process"

        def create_competing_destination(source, destination):
            Path(destination).write_bytes(competing_bytes)
            return real_link(source, destination)

        with patch.object(staging.os, "link", side_effect=create_competing_destination):
            with self.assertRaises(sqlite3.DatabaseError):
                staging.install(self.database, self.trades, self.candles)

        self.assertEqual(self.database.read_bytes(), competing_bytes)

    def test_post_publication_verification_failure_preserves_database(self):
        with patch.object(staging, "_verify_database", side_effect=[None, ValueError("read-back fault")]):
            with self.assertRaisesRegex(ValueError, "read-back fault"):
                staging.install(self.database, self.trades, self.candles)
        self.assertTrue(self.database.is_file())
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM transactions").fetchone(), (1,))

    def test_failure_after_insert_rolls_back_every_table(self):
        with patch.object(staging, "verify", side_effect=ValueError("interruption before commit")):
            with self.assertRaisesRegex(ValueError, "interruption"):
                staging.install(self.database, self.trades, self.candles)
        self.assertFalse(self.database.exists())
        # A retry at the same path must be able to install after rollback.
        self.assertEqual(staging.install(self.database, self.trades, self.candles),
                         "INSTALLED_RESTRICTED_STAGING")


if __name__ == "__main__":
    unittest.main()
