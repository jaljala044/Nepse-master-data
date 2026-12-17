"""P272 regression tests — OHLCV conflict adjudication ledger."""
import csv
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import p272_ohlcv_conflict_adjudication as m  # noqa: E402

CSV = ROOT / "evidence" / "p272_ohlcv_conflict_adjudication_2026-12-01.csv"
JSN = ROOT / "evidence" / "p272_ohlcv_conflict_adjudication_2026-12-01.json"


class TestLedgerIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(csv.DictReader(CSV.open(newline="")))
        cls.summary = json.loads(JSN.read_text())["summary"]

    def test_exactly_1352_rows(self):
        self.assertEqual(len(self.rows), 1352)

    def test_unique_gap_ids(self):
        ids = [r["gap_id"] for r in self.rows]
        self.assertEqual(len(set(ids)), 1352)
        self.assertTrue(all(i.startswith("P266-OHV-") for i in ids))

    def test_dispositions_documented_and_sum(self):
        counts = {}
        for r in self.rows:
            self.assertIn(r["disposition"], m.DISPOSITIONS)
            counts[r["disposition"]] = counts.get(
                r["disposition"], 0) + 1
        self.assertEqual(sum(counts.values()), 1352)
        self.assertEqual(
            counts, self.summary["totals"]["by_disposition"])

    def test_every_row_has_reason_and_evidence(self):
        for r in self.rows:
            self.assertTrue(r["reason"], r["gap_id"])
            for k in ("p240_evidence", "p226_evidence",
                      "recon_evidence", "control_evidence"):
                self.assertTrue(r[k], (r["gap_id"], k))
            self.assertEqual(r["admitted_records"], "0")

    def test_field_verdicts_parse_and_cover_fields(self):
        for r in self.rows:
            fv = json.loads(r["field_verdicts"])
            self.assertTrue(fv, r["gap_id"])
            self.assertEqual({v["field"] for v in fv},
                             set(r["fields"].split("|")))
            for v in fv:
                self.assertIn(v["verdict"],
                              {"AGREES_ON_RECOMPUTE", "DIFFERS",
                               "MISSING_RECON", "MISSING_CONTROL",
                               "BOTH_MISSING", "INVALID_NUMERIC_EVIDENCE"})

    def test_class_disposition_consistency(self):
        # class-based dispositions must match register class
        for r in self.rows:
            if r["conflict_class"] == "close_semantics_difference":
                self.assertEqual(r["disposition"],
                                 "CLOSE_SEMANTICS_UNRESOLVED")
            elif r["conflict_class"] == "volume_mismatch":
                self.assertEqual(r["disposition"],
                                 "VOLUME_OR_TURNOVER_CONFLICT")

    def test_no_winner_selected(self):
        # ledger must not contain adjudicated/winning values
        for r in self.rows:
            self.assertNotIn("winner", r["disposition"].lower())
            self.assertNotIn("selected", r["disposition"].lower())
        self.assertFalse(self.summary["production_activation"])
        self.assertEqual(self.summary["admitted_records"], 0)


class TestVersionedOutputValidation(unittest.TestCase):
    def _fixture(self, mutate=None, drop_column=None):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        out_dir = Path(temp.name) / "versioned"
        out_dir.mkdir()
        archive_root = Path(temp.name) / "archive"
        date = "2016-01-01"
        year = date[:4]
        expected = [
            ("inventory", m.P266_CSV),
            ("register", m.P240_CSV),
            ("mismatch", m.P226_CSV),
            ("identity", m.IDENTITY_CSV),
            ("reconstruction", m.RECON_DIR / f"{date}.csv"),
            ("control", m.CONTROL_DIR / f"ohlcv_verified_{year}.csv"),
            ("secondary_annotation", archive_root / "data" / "staging" /
             "srijan_nepse_data" / "daily" / year / f"{date}.csv"),
            ("ca_readiness", m.P248_READINESS),
        ]
        entries = [
            {"role": role, "path": str(path), "status": "MISSING",
             "sha256": None, "bytes": None}
            for role, path in expected
        ]
        source_manifest = m._manifest_payload(
            {(entry["role"], entry["path"]): entry for entry in entries})
        refs = m._row_source_refs(source_manifest, archive_root, date)
        row = {
            "gap_id": "gap-1", "trade_date": date, "symbol": "ABC",
            "source_manifest_sha256": source_manifest["sha256"],
            "source_manifest_refs": json.dumps(refs, sort_keys=True),
            "field_verdicts": json.dumps([], sort_keys=True),
            "srijan_present": "False",
            "disposition": "UNRESOLVED_INSUFFICIENT_EVIDENCE",
            "reason": "fixture evidence remains unresolved",
            "ca_readiness": "NOT_READY", "admitted_records": "0",
        }
        fieldnames = list(row)
        payload = {
            "summary": {
                "generated_at": "2026-12-17T00:00:00+00:00",
                "archive_root": str(archive_root),
                "consumed_source_manifest": source_manifest,
                "admitted_records": 0,
                "production_activation": False,
            },
            "rows": [{
                **row,
                "source_manifest_refs": refs,
                "field_verdicts": [],
                "srijan_present": False,
                "admitted_records": 0,
            }],
        }
        if drop_column:
            fieldnames.remove(drop_column)
            row.pop(drop_column, None)
            payload["rows"][0].pop(drop_column, None)
        if mutate:
            mutate([row], payload)
        with (out_dir / m.OUT_CSV.name).open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerow(row)
        (out_dir / m.OUT_JSON.name).write_text(
            json.dumps(payload, indent=1, sort_keys=True) + "\\n",
            encoding="utf-8")
        (out_dir / m.DOC.name).write_text("test report", encoding="utf-8")
        outputs = {}
        for key, name in (("csv", m.OUT_CSV.name),
                          ("json", m.OUT_JSON.name), ("doc", m.DOC.name)):
            path = out_dir / name
            outputs[key] = {
                "path": name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "bytes": path.stat().st_size,
            }
        (out_dir / m.MANIFEST_NAME).write_text(json.dumps({
            "artifact": "p272_ohlcv_conflict_adjudication",
            "manifest_version": 1, "complete": True,
            "run_id": payload["summary"]["generated_at"],
            "source_manifest_sha256": source_manifest["sha256"],
            "outputs": outputs, "admitted_records": 0,
            "production_activation": False,
        }, indent=1, sort_keys=True) + "\\n", encoding="utf-8")
        return out_dir, [row], fieldnames

    def test_rejects_csv_with_missing_output_column(self):
        out_dir, rows, fieldnames = self._fixture(drop_column="reason")
        problems = m._validate_versioned_output(out_dir, rows, fieldnames)
        self.assertIn(
            "CSV header does not match the complete versioned output column set",
            problems)

    def test_rejects_non_ascii_admitted_record_integer_without_traceback(self):
        def mutate(rows, payload):
            rows[0]["admitted_records"] = "²"
            payload["rows"][0]["admitted_records"] = 0
        out_dir, rows, fieldnames = self._fixture(mutate=mutate)
        problems = m._validate_versioned_output(out_dir, rows, fieldnames)
        self.assertTrue(any("CSV/JSON semantic row mismatch" in p for p in problems))

    def test_rejects_unsafe_json_summary_controls(self):
        def mutate(rows, payload):
            payload["summary"]["admitted_records"] = 1
            payload["summary"]["production_activation"] = True
        out_dir, rows, fieldnames = self._fixture(mutate=mutate)
        problems = m._validate_versioned_output(out_dir, rows, fieldnames)
        self.assertTrue(any("versioned summary has unsafe admission/activation" in p
                            for p in problems))

    def test_requires_nonempty_matching_run_identifier(self):
        def mutate(rows, payload):
            payload["summary"]["generated_at"] = ""
        out_dir, rows, fieldnames = self._fixture(mutate=mutate)
        problems = m._validate_versioned_output(out_dir, rows, fieldnames)
        self.assertTrue(any("run id must be nonempty" in p for p in problems))


class TestHelpers(unittest.TestCase):
    def test_num_decimal_normalization(self):
        self.assertEqual(m._num("365.0"), m._num("365"))
        self.assertIsNone(m._num(""))
        self.assertIsNone(m._num("abc"))

    def test_eq(self):
        self.assertTrue(m._eq("365.0", "365"))
        self.assertFalse(m._eq("365", "362"))
        self.assertFalse(m._eq("", "365"))

    def test_field_verdicts_missing_both(self):
        fv = m._field_verdicts(["open"], None, None, None)
        self.assertEqual(fv[0]["verdict"], "BOTH_MISSING")

    def test_invalid_numeric_is_not_reported_as_a_source_difference(self):
        verdicts = m._field_verdicts(
            ["high"], {"high": "N/A"}, {"high": "10"}, None)
        self.assertEqual(verdicts[0]["recon_value"], "N/A")
        self.assertEqual(verdicts[0]["control_value"], "10")
        self.assertEqual(verdicts[0]["verdict"], "INVALID_NUMERIC_EVIDENCE")
        status, _ = m._disposition(
            ("ABC", "2016-01-01"), {}, {"class": "price_mismatch"},
            ["high"], {"high": "N/A"}, {"high": "10"}, None,
            set(), set(), {"ABC": {"security_id": "1"}}, verdicts, "NOT_READY")
        self.assertEqual(status, "UNRESOLVED_INSUFFICIENT_EVIDENCE")

    def test_disposition_missing_source(self):
        d, _ = m._disposition(("X", "2015-01-01"), {}, None, ["open"],
                              None, {"source_id": "chukul"}, None,
                              set(), set(), {}, [], "NOT_READY")
        self.assertEqual(d, "DUPLICATE_OR_MISSING_SOURCE_RECORD")

    def test_disposition_same_lineage(self):
        recon = {"lineage": "chukul_historydata", "source": "x"}
        ctrl = {"source_id": "chukul_historydata"}
        d, _ = m._disposition(("X", "2015-01-01"), {},
                              {"class": "price_mismatch"}, ["open"],
                              recon, ctrl, None, set(), set(),
                              {"X": {"security_id": "1"}},
                              [{"field": "open", "verdict": "DIFFERS"}],
                              "NOT_READY")
        self.assertEqual(d, "SOURCE_LINEAGE_NOT_INDEPENDENT")


if __name__ == "__main__":
    unittest.main()
