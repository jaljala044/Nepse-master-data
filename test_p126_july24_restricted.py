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

    def test_failure_after_insert_rolls_back_every_table(self):
        with patch.object(staging, "verify", side_effect=ValueError("interruption before commit")):
            with self.assertRaisesRegex(ValueError, "interruption"):
                staging.install(self.database, self.trades, self.candles)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("SELECT name FROM sqlite_master").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
