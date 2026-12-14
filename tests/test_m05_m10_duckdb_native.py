"""Native DuckDB smoke tests for the observed M05-M10 v4.4 schema.

Hosted CI qualification trigger revision: 2026-12-14 (cache setup corrected).

All fixtures are synthetic. These tests do not open production databases,
source files, or the external NEPSE volume.
"""
import tempfile
import unittest
from pathlib import Path

import duckdb


class NativeDuckDBQualificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "synthetic_v44.duckdb"
        con = duckdb.connect(str(self.db_path))
        con.execute("CREATE TABLE done(sha VARCHAR, status VARCHAR, detail VARCHAR, rows BIGINT)")
        con.execute("CREATE TABLE meta(k VARCHAR, v VARCHAR)")
        con.execute("CREATE TABLE provenance(sha VARCHAR, locator VARCHAR, id VARCHAR)")
        con.execute("CREATE TABLE _conflict_keys(business_key VARCHAR)")
        con.execute("CREATE TABLE _v44_steps(stage VARCHAR, part VARCHAR, n BIGINT, path VARCHAR)")
        con.execute("CREATE TABLE _v44_identity(k VARCHAR, v VARCHAR)")
        con.execute("CREATE TABLE source_check(path VARCHAR, sha VARCHAR, status VARCHAR, detail VARCHAR)")
        con.execute("INSERT INTO done VALUES (?, ?, ?, ?)", ["a" * 64, "PARSED", "", 3])
        con.execute("INSERT INTO provenance VALUES (?, ?, ?)", ["a" * 64, "1508", "record-1"])
        con.execute("INSERT INTO _conflict_keys VALUES (?)", ["business-key-1"])
        con.execute("INSERT INTO _v44_steps VALUES (?, ?, ?, ?)", ["prov_verify", "000", 3, "synthetic"])
        con.execute("INSERT INTO _v44_identity VALUES (?, ?)", ["format", "v44-reduction-1"])
        con.execute("INSERT INTO source_check VALUES (?, ?, ?, ?)", ["synthetic.csv", "a" * 64, "REVIEW_ONLY", "fixture"])
        con.close()

    def tearDown(self):
        self.tmp.cleanup()

    def connect_read_only(self):
        return duckdb.connect(str(self.db_path), read_only=True)

    def test_native_duckdb_import_and_version(self):
        self.assertTrue(duckdb.__version__)

    def test_database_opens_read_only(self):
        con = self.connect_read_only()
        try:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM done").fetchone()[0], 1)
        finally:
            con.close()

    def test_observed_done_schema(self):
        con = self.connect_read_only()
        try:
            cols = [r[0] for r in con.execute("DESCRIBE done").fetchall()]
            self.assertEqual(cols, ["sha", "status", "detail", "rows"])
        finally:
            con.close()

    def test_observed_provenance_schema(self):
        con = self.connect_read_only()
        try:
            cols = [r[0] for r in con.execute("DESCRIBE provenance").fetchall()]
            self.assertEqual(cols, ["sha", "locator", "id"])
        finally:
            con.close()

    def test_checkpoint_status_counts(self):
        con = self.connect_read_only()
        try:
            rows = con.execute("SELECT status, COUNT(*) FROM done GROUP BY status").fetchall()
            self.assertEqual(rows, [("PARSED", 1)])
        finally:
            con.close()

    def test_provenance_join_is_readable(self):
        con = self.connect_read_only()
        try:
            row = con.execute("SELECT d.sha, p.locator, p.id FROM done d JOIN provenance p USING (sha)").fetchone()
            self.assertEqual(row, ("a" * 64, "1508", "record-1"))
        finally:
            con.close()

    def test_conflict_inventory_is_readable(self):
        con = self.connect_read_only()
        try:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM _conflict_keys").fetchone()[0], 1)
        finally:
            con.close()

    def test_partition_completion_evidence_is_readable(self):
        con = self.connect_read_only()
        try:
            row = con.execute("SELECT stage, part, n FROM _v44_steps").fetchone()
            self.assertEqual(row, ("prov_verify", "000", 3))
        finally:
            con.close()

    def test_identity_and_source_check_are_readable(self):
        con = self.connect_read_only()
        try:
            identity = con.execute("SELECT v FROM _v44_identity WHERE k='format'").fetchone()[0]
            check = con.execute("SELECT status FROM source_check").fetchone()[0]
            self.assertEqual(identity, "v44-reduction-1")
            self.assertEqual(check, "REVIEW_ONLY")
        finally:
            con.close()

    def test_read_only_connection_rejects_write(self):
        con = self.connect_read_only()
        try:
            with self.assertRaises(Exception):
                con.execute("INSERT INTO done VALUES ('b', 'PARSED', '', 1)")
        finally:
            con.close()

    def test_database_file_is_not_modified_by_read_only_checks(self):
        before = self.db_path.stat().st_size
        con = self.connect_read_only()
        try:
            con.execute("SELECT COUNT(*) FROM done").fetchone()
        finally:
            con.close()
        self.assertEqual(self.db_path.stat().st_size, before)


if __name__ == "__main__":
    unittest.main()
