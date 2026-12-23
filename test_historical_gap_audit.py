"""Regression tests for the historical gap audit tooling.

Validates register schema, classification vocabulary, population
reconciliation, no-double-counting and input integrity. Read-only:
does not modify any source file.
"""
import csv
import hashlib
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tools.historical_gap_audit.hga_lib import (AUDIT_START, GAP_CLASSES,
                                               LATEST_QUALIFIED_SESSION,
                                               OUT, INPUT_PINS, INPUTS)

EVID = OUT
AUDIT_ARTIFACTS_AVAILABLE = all(os.path.exists(os.path.join(EVID, name)) for name in (
    "calendar_audit_summary.json", "historical_data_gap_audit.json",
    "missing_turnover_records.csv", "historical_coverage_by_date.csv",
)) and os.path.exists(INPUTS)
SCHEMA = ["trading_date", "symbol", "security_id", "missing_data_type",
          "missing_field", "expected_record_count", "actual_record_count",
          "missing_record_count", "gap_classification", "source_repository",
          "source_branch", "source_commit_sha", "source_file_path",
          "source_sha256", "available_recovery_sources", "evidence_reference",
          "data_quality", "recovery_status", "responsible_agent"]

REGISTER_FILES = [
    "trading_calendar_gap_report.csv",
    "missing_floorsheet_dates.csv",
    "incomplete_floorsheet_transactions.csv",
    "missing_ohlcv_records.csv",
    "missing_turnover_records.csv",
    "missing_broker_records.csv",
    "missing_index_and_sector_data.csv",
    "missing_corporate_action_evidence.csv",
]


def read(name):
    p = os.path.join(EVID, name)
    with open(p, newline="") as f:
        return list(csv.DictReader(f))


@unittest.skipUnless(AUDIT_ARTIFACTS_AVAILABLE, "requires the owner's local historical audit inputs and generated evidence")
class TestRegisterSchema(unittest.TestCase):
    def test_all_required_outputs_exist(self):
        required = [
            "historical_source_inventory.csv", "trading_calendar_gap_report.csv",
            "missing_floorsheet_dates.csv", "incomplete_floorsheet_transactions.csv",
            "missing_ohlcv_records.csv", "missing_turnover_records.csv",
            "missing_broker_records.csv", "missing_index_and_sector_data.csv",
            "missing_corporate_action_evidence.csv",
            "historical_coverage_by_year.csv", "historical_coverage_by_date.csv",
            "consolidated_data_recovery_backlog.csv",
            "historical_data_gap_audit.json", "AUDIT_REPORT.md",
            "SHA256SUMS.txt", "REPRODUCE.md",
            "HANDOVER_AGENT8.md", "HANDOVER_AGENT9.md",
            "AGENT11_QUALIFICATION_EVIDENCE.md",
        ]
        for name in required:
            self.assertTrue(os.path.exists(os.path.join(EVID, name)), name)

    def test_register_schema_columns(self):
        for name in REGISTER_FILES:
            with open(os.path.join(EVID, name), newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                self.assertEqual(reader.fieldnames, SCHEMA, name)
                for row in reader:
                    self.assertNotIn(None, row, name)

    def test_classification_vocabulary(self):
        valid = set(GAP_CLASSES) | {""}
        for name in REGISTER_FILES:
            for r in read(name):
                self.assertIn(r["gap_classification"], valid,
                              f"{name}:{r.get('trading_date')}:{r.get('gap_classification')}")


@unittest.skipUnless(AUDIT_ARTIFACTS_AVAILABLE, "requires the owner's local historical audit inputs and generated evidence")
class TestPopulationReconciliation(unittest.TestCase):
    def test_turnover_missing_population(self):
        rows = read("missing_turnover_records.csv")
        self.assertEqual(len(rows), 127777)
        keys = {(r["symbol"], r["trading_date"]) for r in rows}
        self.assertEqual(len(keys), 127777)  # no double counting

    def test_turnover_classification_decomposition(self):
        from collections import Counter
        c = Counter(r["gap_classification"] for r in read("missing_turnover_records.csv"))
        self.assertEqual(c["AVAILABLE_NOT_IMPORTED"], 34362)
        self.assertEqual(c["PARTIALLY_AVAILABLE"], 88560)
        self.assertEqual(c["SOURCE_CONFLICT"], 1712)
        self.assertEqual(c["MISSING_ALL_ACCESSIBLE_SOURCES"], 3143)
        self.assertEqual(sum(c.values()), 127777)

    def test_dedup_rows_in_ohlcv_register(self):
        rows = [r for r in read("missing_ohlcv_records.csv")
                if r["missing_field"] == "canonical_admission"]
        self.assertEqual(len(rows), 177974)

    def test_restricted_636_rows_reconciled(self):
        rows = [r for r in read("incomplete_floorsheet_transactions.csv")
                if r["missing_field"] == "broker_adjudication_flag"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["actual_record_count"], "636")

    def test_reported_populations_in_master_json(self):
        d = json.load(open(os.path.join(EVID, "historical_data_gap_audit.json")))
        rp = d["reported_populations_reconciled"]
        for k in ("211311_blocked_certification_records",
                  "127777_SOURCE_TURNOVER_MISSING",
                  "159442_hold_only_extension_observations",
                  "177974_distinct_price_history_keys",
                  "636_restricted_floorsheet_rows"):
            self.assertIn(k, rp)


@unittest.skipUnless(AUDIT_ARTIFACTS_AVAILABLE, "requires the owner's local historical audit inputs and generated evidence")
class TestCalendarAndCoverage(unittest.TestCase):
    def test_open_session_denominators(self):
        cal = json.load(open(os.path.join(EVID, "calendar_audit_summary.json")))
        self.assertEqual(cal["verified_open_sessions_2015_2026"], 2719)
        self.assertEqual(cal["audit_window"], [AUDIT_START, LATEST_QUALIFIED_SESSION])

    def test_no_missing_floorsheet_dates_fully_absent(self):
        rows = read("missing_floorsheet_dates.csv")
        fully = [r for r in rows
                 if r["gap_classification"] == "MISSING_ALL_ACCESSIBLE_SOURCES"]
        self.assertEqual(fully, [])

    def test_coverage_by_year_rows(self):
        rows = read("historical_coverage_by_year.csv")
        self.assertEqual([int(r["year"]) for r in rows], list(range(2015, 2027)))
        for r in rows:
            sess = int(r["verified_trading_sessions"])
            fs_ok = int(r["floorsheet_dates_with_transactions"])
            fs_inc = int(r["floorsheet_dates_incomplete_or_missing"])
            self.assertLessEqual(fs_ok + fs_inc, sess + 2)  # +2 exceptional tolerance

    def test_coverage_by_date_rows(self):
        rows = read("historical_coverage_by_date.csv")
        self.assertEqual(len(rows), 2719)
        for r in rows:
            self.assertIn(r["calendar_status"],
                          ("verified_open", "verified_exceptional_open",
                           "project_accepted_open"))


@unittest.skipUnless(AUDIT_ARTIFACTS_AVAILABLE, "requires the owner's local historical audit inputs and generated evidence")
class TestInputIntegrity(unittest.TestCase):
    def test_missing_register_is_not_empty_evidence(self):
        with self.assertRaises(FileNotFoundError):
            read("__nonexistent_register__.csv")

    def test_overlay_sha256_pin(self):
        p = INPUT_PINS["turnover_overlay"]["local"]
        h = hashlib.sha256(open(p, "rb").read()).hexdigest()
        self.assertEqual(h, INPUT_PINS["turnover_overlay"]["sha256"])

    def test_turnover_never_zero_filled(self):
        # missing turnover register must not fabricate values
        for r in read("missing_turnover_records.csv")[:5000]:
            self.assertNotIn(r["data_quality"], ("0", "0.0"))
            self.assertEqual(r["missing_field"], "turnover")

    def test_admitted_records_zero_everywhere(self):
        d = json.load(open(os.path.join(EVID, "historical_data_gap_audit.json")))
        self.assertEqual(d["admitted_records"], 0)
        self.assertEqual(d["production"], "HOLD")
        self.assertEqual(d["ai_buy"], "DISABLED")
        self.assertEqual(d["expenditure_usd"], 0)


class TestSuccessorPhysicalEvidence(unittest.TestCase):
    def test_original_manifest_checksums(self):
        from pathlib import Path
        from tools.historical_gap_audit.hga_lib import sha256_file
        root = Path(EVID).resolve()
        entries = (root / "SHA256SUMS.txt").read_text().splitlines()
        self.assertEqual(len(entries), 27)
        seen = set()
        for entry in entries:
            digest, name = entry.split(maxsplit=1)
            target = (root / name).resolve()
            self.assertEqual(target.parent, root)
            self.assertNotIn(target, seen)
            seen.add(target)
            self.assertEqual(sha256_file(target), digest, name)

    def test_inventory_data_rows(self):
        with open(os.path.join(EVID, "historical_source_inventory.csv"),
                  newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            self.assertTrue(reader.fieldnames)
            self.assertEqual(sum(1 for _ in reader), 245254)

    def test_date_reconciliation_matches_original_registers(self):
        from pathlib import Path
        root = Path(EVID)
        successor = root.parent / "historical_gap_audit_correction_2026-12-07"
        with (successor / "date_reconciliation.json").open() as f:
            corrected = json.load(f)
        with (root / "ohlcv_turnover_audit_summary.json").open() as f:
            original = json.load(f)
        with (root / "supplementary_audit_summary.json").open() as f:
            supplementary = json.load(f)
        rows = read("historical_coverage_by_date.csv")
        dates = {r["trading_date"] for r in rows}
        self.assertEqual(len(dates), len(rows))
        self.assertEqual(len(dates), 2719)
        missing = {r["trading_date"] for r in rows
                   if r["canonical_ohlcv_present"] == "False"}
        self.assertEqual(len(missing), 159)
        self.assertEqual(missing, set(original["open_sessions_missing_canonical_ohlcv"]))
        self.assertEqual(missing, set(corrected["missing_canonical_dates"]))
        index = {r["trading_date"] for r in rows
                 if r["market_index_present"] == "False"}
        self.assertEqual(len(index), 2524)
        self.assertEqual(index, set(corrected["missing_index_dates"]))
        restricted = set(supplementary["restricted_dates_excluded_from_broker_market"])
        self.assertEqual(len(index & restricted), 12)
        self.assertEqual(len(index - restricted), 2512)

    def test_date_set_serialization_is_deterministic(self):
        import tempfile
        import subprocess
        from pathlib import Path
        script = ("from tools.historical_gap_audit.hga_lib import write_json; "
                  "import sys; write_json(sys.argv[1], "
                  "{'dates': {'2026-11-27', '2015-01-01', '2024-03-10'}})")
        with tempfile.TemporaryDirectory() as tmp:
            outputs = []
            for seed in ("1", "73", "902"):
                path = Path(tmp) / (seed + ".json")
                subprocess.run([sys.executable, "-c", script, str(path)],
                               env={**os.environ, "PYTHONHASHSEED": seed},
                               cwd=os.path.dirname(os.path.abspath(__file__)),
                               check=True)
                outputs.append(path.read_bytes())
            self.assertEqual(outputs[0], outputs[1])
            self.assertEqual(outputs[1], outputs[2])
            self.assertEqual(json.loads(outputs[0])["dates"],
                             ["2015-01-01", "2024-03-10", "2026-11-27"])


class TestPortability(unittest.TestCase):
    def test_source_evidence_paths_ignore_hga_output(self):
        import subprocess
        root = os.path.dirname(os.path.abspath(__file__))
        script = (
            "import sys; sys.path.insert(0, 'tools/historical_gap_audit');"
            "import hga_lib, floorsheet_audit, calendar_audit, report_audit,"
            " supplementary_audit, ohlcv_turnover_audit;"
            "print(hga_lib.EVIDENCE);"
            "print(floorsheet_audit.EVID); print(calendar_audit.EVID);"
            "print(report_audit.EVID); print(supplementary_audit.EVID);"
            "print(ohlcv_turnover_audit.EVID); print(calendar_audit.WORKTREE)")
        env = {**os.environ, "HGA_OUTPUT": "/tmp/hga-relocated-output"}
        out = subprocess.run([sys.executable, "-c", script], cwd=root, env=env,
                             capture_output=True, text=True, check=True).stdout.splitlines()
        expected_evidence = os.path.join(root, "evidence")
        self.assertEqual(out, [expected_evidence] * 6 + [root])

    def test_stage_modules_bind_all_hga_lib_constants(self):
        # Regression: inventory_audit referenced STORAGE_AUDIT without
        # importing it, crashing main() with NameError only at run time.
        import ast
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                        "tools", "historical_gap_audit"))
        import hga_lib
        lib_names = {n for n in dir(hga_lib) if n.isupper()}
        audit_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 "tools", "historical_gap_audit")
        stages = [n for n in os.listdir(audit_dir)
                  if n.endswith(".py") and n != "hga_lib.py" and n != "run_all.sh"]
        for name in sorted(stages):
            path = os.path.join(audit_dir, name)
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=path)
            bound = set()
            loaded = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    bound.update(a.name for a in node.names)
                elif isinstance(node, ast.Import):
                    bound.update(a.asname or a.name.split(".")[0] for a in node.names)
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                       ast.ClassDef)):
                    bound.add(node.name)
                elif isinstance(node, ast.Name):
                    if isinstance(node.ctx, ast.Load):
                        loaded.add(node.id)
                    else:
                        bound.add(node.id)
                elif isinstance(node, (ast.arg,)):
                    bound.add(node.arg)
                elif isinstance(node, ast.ExceptHandler) and node.name:
                    bound.add(node.name)
            unbound = {n for n in loaded
                       if n.isupper() and n in lib_names and n not in bound}
            self.assertEqual(unbound, set(),
                             f"{name} uses hga_lib constants without importing them")

    def test_audit_modules_have_no_machine_absolute_paths(self):
        audit_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 "tools", "historical_gap_audit")
        for name in os.listdir(audit_dir):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(audit_dir, name), encoding="utf-8") as f:
                text = f.read()
            for marker in ("/Volumes/", "/Users/"):
                self.assertNotIn(marker, text, name)


if __name__ == "__main__":
    unittest.main()
