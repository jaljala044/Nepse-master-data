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

    def test_cleanup_guard_preserves_any_durable_schema(self):
        self.assertEqual(staging.install(self.database, self.trades, self.candles),
                         "INSTALLED_RESTRICTED_STAGING")
        reserved = self.database.stat()
        self.assertFalse(staging._reservation_is_confirmed_empty(self.database, reserved))

    def test_cleanup_guard_allows_only_owned_empty_reservation(self):
        self.database.touch(exist_ok=False)
        reserved = self.database.stat()
        self.assertTrue(staging._reservation_is_confirmed_empty(self.database, reserved))
        replacement = self.database.with_suffix(".replacement")
        replacement.touch()
        self.assertFalse(staging._reservation_is_confirmed_empty(replacement, reserved))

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
