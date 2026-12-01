#!/usr/bin/env python3
"""P151 dynamic evidence readiness regression tests.

Covers the pure compute_readiness core plus CLI run with a synthetic
capture root. Fail-closed guarantees under test:

- archive integrity errors -> READINESS_UNKNOWN for every symbol
- official vs non-official capture distinction preserved
- missing probe evidence -> ACQUISITION_STATUS_UNKNOWN, never assumed
- all sources unreachable -> ACQUISITION_BLOCKED
- admitted_records=0 everywhere
"""
import importlib.util
import io
import json
import contextlib
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _load():
    spec = importlib.util.spec_from_file_location(
        "p151", ROOT / "tools" / "p151_dynamic_evidence_readiness.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sym(symbol="TEST", **over):
    rec = {
        "symbol": symbol, "cohort": "scanner_unverified_62",
        "status": "PARTIAL_PRIMARY", "tier": "T",
        "security_id": 1234, "isin": "NPE123A00001",
        "required_primary_evidence": ["NEPSE circular"],
        "identity_boundary_case": False, "sparse_or_relisted_review": False,
    }
    rec.update(over)
    return rec


def _cap(cid="cap-1", authority="official", symbol="TEST", **over):
    rec = {"capture_id": cid, "source_authority": authority,
           "symbol": symbol, "isin": None, "security_id": None,
           "document_kind": "listing_record", "effective_date": "2020-01-01"}
    rec.update(over)
    return rec


def _probe(status=200, source="NEPSE official API (nepalstock.com.np)"):
    return {"artifact": "p150_public_source_capture_results",
            "probes": [{"source": source, "http_status": status,
                        "failure_category": None if status == 200
                        else "network_tls_stall",
                        "credentials_required": False,
                        "retrieved_at": "2026-12-01T00:00:00+00:00"}]}


class TestSourceAvailability(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def test_missing_probe_report_gives_empty_map(self):
        self.assertEqual(self.mod.source_availability(None), {})
        self.assertEqual(self.mod.source_availability({}), {})
        self.assertEqual(self.mod.source_availability({"probes": "bad"}), {})

    def test_probe_parsing(self):
        avail = self.mod.source_availability(_probe(status=200))
        src = "NEPSE official API (nepalstock.com.np)"
        self.assertTrue(avail[src]["reachable"])
        avail2 = self.mod.source_availability(_probe(status=None))
        self.assertFalse(avail2[src]["reachable"])
        self.assertEqual(avail2[src]["failure_category"], "network_tls_stall")


class TestComputeReadiness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def _matrix(self, *syms):
        return {"symbols": list(syms)}

    def test_official_capture_present_review(self):
        rep = self.mod.compute_readiness(
            self._matrix(_sym()), [_cap()], [], _probe(status=200))
        r = rep["symbols"][0]
        self.assertEqual(r["readiness_state"], "OFFICIAL_EVIDENCE_PRESENT_REVIEW")
        self.assertIsNone(r["acquisition_state"])
        self.assertEqual(r["official_capture_ids"], ["cap-1"])
        self.assertEqual(rep["admitted_records"], 0)
        self.assertEqual(r["admitted_records"], 0)

    def test_non_official_only(self):
        rep = self.mod.compute_readiness(
            self._matrix(_sym()), [_cap(authority="secondary")], [],
            _probe(status=200))
        r = rep["symbols"][0]
        self.assertEqual(r["readiness_state"], "NON_OFFICIAL_EVIDENCE_ONLY")
        self.assertEqual(r["non_official_capture_ids"], ["cap-1"])

    def test_no_capture_all_sources_blocked(self):
        rep = self.mod.compute_readiness(
            self._matrix(_sym()), [], [], _probe(status=None))
        r = rep["symbols"][0]
        self.assertEqual(r["readiness_state"], "NO_EVIDENCE_CAPTURED")
        self.assertEqual(r["acquisition_state"],
                         "ACQUISITION_BLOCKED_ALL_SOURCES_UNREACHABLE")

    def test_no_capture_awaiting_when_reachable(self):
        rep = self.mod.compute_readiness(
            self._matrix(_sym()), [], [], _probe(status=200))
        r = rep["symbols"][0]
        self.assertEqual(r["acquisition_state"], "AWAITING_CAPTURE")

    def test_no_probe_evidence_is_unknown_not_assumed(self):
        rep = self.mod.compute_readiness(
            self._matrix(_sym()), [], [], None)
        r = rep["symbols"][0]
        self.assertEqual(r["readiness_state"], "NO_EVIDENCE_CAPTURED")
        self.assertEqual(r["acquisition_state"],
                         "ACQUISITION_STATUS_UNKNOWN_NO_PROBE")
        self.assertFalse(rep["probe_evidence_present"])

    def test_archive_errors_fail_closed_all_symbols(self):
        rep = self.mod.compute_readiness(
            self._matrix(_sym("AAA"), _sym("BBB")),
            [_cap(symbol="AAA")], ["import index malformed JSON: x"],
            _probe(status=200))
        self.assertEqual(rep["archive"]["state"], "DEGRADED")
        for r in rep["symbols"]:
            self.assertEqual(r["readiness_state"],
                             "READINESS_UNKNOWN_ARCHIVE_ERRORS")

    def test_security_id_and_isin_matching(self):
        matrix = self._matrix(_sym(security_id=9306, isin=None))
        rep = self.mod.compute_readiness(
            matrix, [_cap(symbol="OTHER", isin=None, security_id="9306")],
            [], _probe(status=200))
        self.assertEqual(rep["symbols"][0]["readiness_state"],
                         "OFFICIAL_EVIDENCE_PRESENT_REVIEW")

    def test_bool_security_id_never_matches(self):
        matrix = self._matrix(_sym(security_id=True))
        rep = self.mod.compute_readiness(
            matrix, [_cap(symbol="OTHER", security_id=1)], [],
            _probe(status=200))
        self.assertEqual(rep["symbols"][0]["readiness_state"],
                         "NO_EVIDENCE_CAPTURED")

    def test_state_counts_and_sorting(self):
        matrix = self._matrix(
            _sym("AAA"), _sym("BBB", cohort="masterdata_only_15"))
        rep = self.mod.compute_readiness(
            matrix, [_cap(symbol="AAA")], [], _probe(status=200))
        self.assertEqual(rep["total_symbols"], 2)
        self.assertEqual(rep["state_counts"]["OFFICIAL_EVIDENCE_PRESENT_REVIEW"], 1)
        self.assertEqual(rep["state_counts"]["NO_EVIDENCE_CAPTURED"], 1)
        # scanner_unverified_62 sorts before masterdata_only_15
        self.assertEqual(rep["symbols"][0]["symbol"], "AAA")

    def test_malformed_matrix_rejected(self):
        with self.assertRaises(ValueError):
            self.mod.compute_readiness({"symbols": "bad"}, [], [], None)
        with self.assertRaises(ValueError):
            self.mod.compute_readiness({"symbols": [{}]}, [], [], None)


class TestCliRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def _run(self, captures_root: Path, out: Path):
        class A:
            pass
        a = A()
        a.captures_root = str(captures_root)
        a.out = str(out)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.mod.cmd_run(a)
        return rc, buf.getvalue()

    def test_run_with_empty_capture_root(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "caps"
            root.mkdir()
            out = Path(td) / "out.json"
            rc, log = self._run(root, out)
            self.assertEqual(rc, 0)
            rep = json.loads(out.read_text())
            self.assertEqual(rep["admitted_records"], 0)
            self.assertEqual(rep["total_symbols"], 77)
            # real probe evidence exists -> all-unreachable => blocked states
            self.assertTrue(rep["probe_evidence_present"])
            self.assertFalse(rep["any_source_reachable"])
            states = {s["readiness_state"] for s in rep["symbols"]}
            self.assertLessEqual(
                states, {"OFFICIAL_EVIDENCE_PRESENT_REVIEW",
                         "NON_OFFICIAL_EVIDENCE_ONLY", "NO_EVIDENCE_CAPTURED"})
            for s in rep["symbols"]:
                if s["readiness_state"] == "NO_EVIDENCE_CAPTURED":
                    self.assertEqual(
                        s["acquisition_state"],
                        "ACQUISITION_BLOCKED_ALL_SOURCES_UNREACHABLE")
            self.assertTrue(out.with_suffix(".csv").is_file())

    def test_run_detects_archive_errors(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "caps"
            root.mkdir()
            (root / "bad_index_dir").mkdir()
            # malformed index file -> scan error
            idx = root / "import_index.json"
            idx.write_text("{not json")
            out = Path(td) / "out.json"
            rc, _ = self._run(root, out)
            self.assertEqual(rc, 0)
            rep = json.loads(out.read_text())
            self.assertEqual(rep["archive"]["state"], "DEGRADED")
            self.assertTrue(rep["archive"]["integrity_errors"])
            for s in rep["symbols"]:
                self.assertEqual(s["readiness_state"],
                                 "READINESS_UNKNOWN_ARCHIVE_ERRORS")


if __name__ == "__main__":
    unittest.main()
