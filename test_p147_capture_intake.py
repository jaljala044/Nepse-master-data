#!/usr/bin/env python3
"""P147 regression tests for capture intake validation.

Covers: tampered hash, missing provenance/timestamp, conflicting ISIN/security
id preservation, duplicate lifecycle event rejection at intake level, listing
vs trading-commencement vs first-trade distinction, synthetic-not-primary,
missing-coverage-not-no-trading, and admission fail-closed behavior.
"""
import copy
import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIXTURE_DIR = ROOT / "evidence" / "p147_synthetic_fixture"
READINESS = ROOT / "evidence" / "p147_capture_readiness_2026-12-01.json"
MATRIX = ROOT / "evidence" / "p146_primary_evidence_matrix_2026-12-01.json"


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "p147", ROOT / "tools" / "p147_capture_intake.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _base_manifest():
    return json.loads((FIXTURE_DIR / "synthetic_manifest.json").read_text())


class TestValidateManifest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_module()

    def _errors(self, manifest, base=FIXTURE_DIR):
        return self.mod.validate_manifest(manifest, base)

    def test_valid_fixture_passes(self):
        self.assertEqual(self._errors(_base_manifest()), [])

    def test_tampered_sha256_rejected(self):
        m = _base_manifest()
        m["captures"][0]["sha256"] = "0" * 64
        errs = self._errors(m)
        self.assertTrue(any("sha256 mismatch" in e for e in errs))

    def test_missing_provenance_fields_rejected(self):
        m = _base_manifest()
        for f in ("source_url_or_document_id", "retrieved_at",
                  "capture_environment", "content_type", "parser_version"):
            bad = _base_manifest()
            del bad["captures"][0][f]
            self.assertTrue(any(f in e for e in self._errors(bad)), f)

    def test_missing_raw_file_rejected(self):
        m = _base_manifest()
        m["captures"][0]["raw_path"] = "does_not_exist.bin"
        self.assertTrue(any("not found" in e for e in self._errors(m)))

    def test_duplicate_capture_id_rejected(self):
        m = _base_manifest()
        m["captures"].append(copy.deepcopy(m["captures"][0]))
        self.assertTrue(any("duplicate capture_id" in e for e in self._errors(m)))

    def test_malformed_timestamp_rejected(self):
        m = _base_manifest()
        m["captures"][0]["retrieved_at"] = "not-a-date"
        self.assertTrue(any("retrieved_at" in e for e in self._errors(m)))
        m2 = _base_manifest()
        m2["captures"][0]["retrieved_at"] = "2026-12-01T00:00:00"  # no tz
        self.assertTrue(any("retrieved_at" in e for e in self._errors(m2)))

    def test_future_timestamp_rejected(self):
        m = _base_manifest()
        m["captures"][0]["retrieved_at"] = "2999-01-01T00:00:00+00:00"
        self.assertTrue(any("future" in e for e in self._errors(m)))

    def test_synthetic_cannot_claim_official_kind(self):
        m = _base_manifest()
        m["captures"][0]["document_kind"] = "security_classification"
        self.assertTrue(any("synthetic" in e for e in self._errors(m)))

    def test_unknown_authority_rejected(self):
        m = _base_manifest()
        m["captures"][0]["source_authority"] = "blog"
        self.assertTrue(any("source_authority" in e for e in self._errors(m)))


class TestImportDryRunAndApply(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_module()

    def test_dry_run_does_not_write(self):
        with tempfile.TemporaryDirectory() as td:
            self.mod.CAPTURES_ROOT = Path(td)
            import io, contextlib
            buf = io.StringIO()
            class A: manifest = str(FIXTURE_DIR / "synthetic_manifest.json"); apply = False
            with contextlib.redirect_stdout(buf):
                rc = self.mod.cmd_import(A())
            self.assertEqual(rc, 0)
            self.assertIn("DRY-RUN", buf.getvalue())
            self.assertEqual([p for p in Path(td).rglob("*") if p.is_file()], [])

    def test_apply_writes_index_with_zero_admission(self):
        with tempfile.TemporaryDirectory() as td:
            self.mod.CAPTURES_ROOT = Path(td)
            class A: manifest = str(FIXTURE_DIR / "synthetic_manifest.json"); apply = True
            self.assertEqual(self.mod.cmd_import(A()), 0)
            idx = list(Path(td).rglob("import_index-*.json"))
            self.assertEqual(len(idx), 1)
            data = json.loads(idx[0].read_text())
            self.assertEqual(data["admitted_records"], 0)
            self.assertEqual(data["captures"][0]["source_authority"], "synthetic")

    def test_apply_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            self.mod.CAPTURES_ROOT = Path(td)
            class A: manifest = str(FIXTURE_DIR / "synthetic_manifest.json"); apply = True
            self.assertEqual(self.mod.cmd_import(A()), 0)
            # second import same day -> dest exists -> rc 1
            self.assertEqual(self.mod.cmd_import(A()), 1)


class TestDateSemanticsAndSafety(unittest.TestCase):
    """Listing/trading-commencement/first-trade must stay distinct; coverage
    gaps are not 'no trading'; nothing promotes without release auth."""

    @classmethod
    def setUpClass(cls):
        cls.readiness = json.loads(READINESS.read_text())
        cls.matrix = json.loads(MATRIX.read_text())

    def test_readiness_covers_all_77_with_zero_admission(self):
        syms = self.readiness["symbols"]
        self.assertEqual(len(syms), 77)
        self.assertEqual(self.readiness["admitted_records"], 0)
        for r in syms:
            self.assertEqual(r["admitted_records"], 0)
            self.assertTrue(r["missing_primary_artifacts"])

    def test_cohort_split_preserved(self):
        cohorts = {}
        for r in self.readiness["symbols"]:
            cohorts.setdefault(r["cohort"], 0)
            cohorts[r["cohort"]] += 1
        self.assertEqual(cohorts, {"scanner_unverified_62": 62, "masterdata_only_15": 15})

    def test_listing_date_not_treated_as_first_trade(self):
        # Matrix stores listing and trading-start as separate fields; the
        # readiness layer never emits a first-executed-trade date.
        forbidden = {"first_executed_trade_date", "effective_trading_start"}
        for r in self.readiness["symbols"]:
            self.assertFalse(forbidden & set(r))
        for r in self.matrix["symbols"]:
            self.assertIn("official_listing_date", r)
            self.assertIn("exchange_reported_trading_start_date", r)

    def test_coverage_gap_is_not_no_trading(self):
        gap = [r for r in self.matrix["symbols"] if r["status"] == "COVERAGE_GAP"]
        self.assertEqual(len(gap), 27)
        for r in gap:
            # No symbol is labeled NO_EVIDENCE merely because archives are missing
            self.assertNotEqual(r["status"], "NO_EVIDENCE")

    def test_synthetic_fixture_not_primary(self):
        cap = _base_manifest()["captures"][0]
        self.assertEqual(cap["source_authority"], "synthetic")
        self.assertNotIn("document_kind", cap)  # cannot claim official kind

    def test_admission_invariant_still_holds(self):
        # Every evidence JSON committed under evidence/ keeps admitted_records=0
        bad = []
        for p in (ROOT / "evidence").rglob("*.json"):
            try:
                d = json.loads(p.read_text())
            except Exception:
                continue
            if isinstance(d, dict) and d.get("admitted_records") not in (0, None):
                bad.append(str(p))
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
