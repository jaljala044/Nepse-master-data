"""Regression tests for incremental candidate import, dedupe and rollback."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools.historical_gap_audit import candidate_store as cs


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


FIELDS = "symbol,security_id,trade_date,amount,low,high,volume".split(",")


class StoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = self.root / "store"
        self.pkg = self.root / "pkg"
        self.pkg.mkdir()

    def _package(self, name="src-a", rows=None, amount="100"):
        if rows is None:
            rows = ["AAA,1,2020-01-05,%s,9,11,100" % amount]
        csv_path = self.pkg / f"{name}.csv"
        csv_path.write_text(",".join(FIELDS) + "\n" + "\n".join(rows) + "\n")
        manifest = {
            "schema": "nepse-turnover-input/v1",
            "sources": [{
                "id": name, "path": f"{name}.csv", "sha256": _sha(csv_path),
                "rows": len(rows), "columns": {f: f for f in FIELDS},
                "lineage": "test-lineage", "basis": "RAW_UNADJUSTED",
                "coverage": "partial", "kind": "floorsheet",
                "cohort": "residual", "revision": "none",
            }],
        }
        mpath = self.pkg / f"{name}-manifest.json"
        mpath.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        return mpath, _sha(mpath)

    def test_import_is_incremental_and_idempotent(self):
        mpath, msha = self._package()
        first = cs.import_package(self.store, mpath, msha)
        self.assertEqual(first["imported"], 1)
        self.assertEqual(first["already_present"], 0)
        second = cs.import_package(self.store, mpath, msha)
        self.assertEqual(second["imported"], 0)
        self.assertEqual(second["already_present"], 1)
        self.assertIsNone(second["batch_id"])
        self.assertEqual(cs.status(self.store)["records"], 1)

    def test_conflicting_payload_rejected_without_write(self):
        m1, s1 = self._package("src-a", amount="100")
        cs.import_package(self.store, m1, s1)
        m2, s2 = self._package("src-a", amount="200")
        with self.assertRaises(cs.DuplicateConflict):
            cs.import_package(self.store, m2, s2)
        self.assertEqual(cs.status(self.store)["records"], 1)

    def test_manifest_hash_mismatch_rejected(self):
        mpath, _ = self._package()
        with self.assertRaises(cs.StoreError):
            cs.import_package(self.store, mpath, "0" * 64)

    def test_source_file_tamper_rejected(self):
        mpath, msha = self._package()
        (self.pkg / "src-a.csv").write_text("tampered\n")
        with self.assertRaises(ValueError):
            cs.import_package(self.store, mpath, msha)

    def test_rollback_restores_prior_state(self):
        m1, s1 = self._package("src-a")
        m2, s2 = self._package("src-b",
                               rows=["BBB,2,2020-01-06,200,19,21,100"])
        # second package needs its own manifest listing both? import separately
        b1 = cs.import_package(self.store, m1, s1)
        b2 = cs.import_package(self.store, m2, s2)
        self.assertEqual(cs.status(self.store)["records"], 2)
        result = cs.rollback(self.store, b2["batch_id"])
        self.assertEqual(result["removed"], 1)
        self.assertEqual(cs.status(self.store)["records"], 1)
        # BBB key is gone; re-import succeeds as new
        again = cs.import_package(self.store, m2, s2)
        self.assertEqual(again["imported"], 1)
        # rolling back the first batch leaves an empty store
        cs.rollback(self.store, b1["batch_id"])
        st = cs.status(self.store)
        self.assertEqual(st["records"], 1)  # only the re-imported BBB remains

    def test_rollback_unknown_batch_fails(self):
        with self.assertRaises(cs.StoreError):
            cs.rollback(self.store, "batch-999999")

    def test_store_state_stays_non_admitting(self):
        mpath, msha = self._package()
        cs.import_package(self.store, mpath, msha)
        state = json.loads((self.store / "state.json").read_text())
        self.assertEqual(state["admitted_records"], 0)
        self.assertEqual(state["production"], "HOLD")


if __name__ == "__main__":
    unittest.main()
