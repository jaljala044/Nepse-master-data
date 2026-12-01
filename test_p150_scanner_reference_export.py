import csv
import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "export_scanner_reference_bundle", ROOT / "tools" / "export_scanner_reference_bundle.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)

MASTER_HEADER = ["security_id", "symbol", "isin", "instrument_type", "permitted_to_trade",
                 "active_status", "classification_trading_start_date", "lifecycle_valid_from",
                 "lifecycle_valid_to", "lifecycle_evidence_status", "lifecycle_evidence_uri",
                 "first_executed_trade_date", "lifecycle_event_count"]


def write_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        w.writerows(rows)


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")


def make_root(root):
    write_csv(root / MOD.SECURITY_MASTER_CSV, MASTER_HEADER, [
        {"security_id": "100", "symbol": "PRIM", "isin": "NPE000A00000", "instrument_type": "equity",
         "permitted_to_trade": "Y", "active_status": "A", "classification_trading_start_date": "2020-01-01",
         "lifecycle_valid_from": "2020-01-01", "lifecycle_valid_to": "2021-01-01",
         "lifecycle_evidence_status": "verified_primary_notice",
         "lifecycle_evidence_uri": "https://nepse.com.np/api/nots/security/classification",
         "first_executed_trade_date": "2020-01-02", "lifecycle_event_count": "1"},
        {"security_id": "200", "symbol": "SEC", "isin": "NPE000A00001", "instrument_type": "equity",
         "permitted_to_trade": "Y", "active_status": "A", "classification_trading_start_date": "2019-01-01",
         "lifecycle_valid_from": "2019-05-05", "lifecycle_valid_to": "",
         "lifecycle_evidence_status": "verified_secondary_notice",
         "lifecycle_evidence_uri": "https://chukul.com/api/data/historydata/data/?symbol=SEC",
         "first_executed_trade_date": "", "lifecycle_event_count": "0"},
        {"security_id": "300", "symbol": "UNV", "isin": "NPE000A00002", "instrument_type": "equity",
         "permitted_to_trade": "Y", "active_status": "A", "classification_trading_start_date": "2010-01-01",
         "lifecycle_valid_from": "", "lifecycle_valid_to": "",
         "lifecycle_evidence_status": "unverified", "lifecycle_evidence_uri": "",
         "first_executed_trade_date": "", "lifecycle_event_count": "0"},
    ])
    write_csv(root / MOD.CORP_REVIEWED_CSV,
              ["symbol", "event_type", "announced_date", "event_date", "quantity_ratio",
               "subscription_price_npr", "reference_price_npr", "adjusted_base_npr", "price_factor",
               "source", "notes"],
              [{"symbol": "SEC", "event_type": "BONUS", "announced_date": "2025-01-02", "event_date": "2025-01-05",
                "quantity_ratio": "0.03", "subscription_price_npr": "", "reference_price_npr": "480.00",
                "adjusted_base_npr": "466.02", "price_factor": "0.9708750000",
                "source": "https://example.test/adjustment", "notes": "reviewed secondary"}])
    write_csv(root / MOD.CORP_ZEUTON_CSV,
              ["symbol", "action_type", "value", "bs_year_label", "detail_raw", "source", "verification_status"],
              [{"symbol": "SEC", "action_type": "BONUS_ISSUE", "value": "10.0", "bs_year_label": "2069/2070",
                "detail_raw": "10.0% bonus (2069/2070)", "source": "zeuton", "verification_status": "UNVERIFIED_SOURCE_ONLY"}])
    write_csv(root / MOD.CORP_SUSPECT_CSV,
              ["symbol", "event_date", "prev_admitted_date", "event_tier", "prev_tier", "overnight_return",
               "price_ratio_bucket", "classification"],
              [{"symbol": "UNV", "event_date": "2025-08-11", "prev_admitted_date": "2025-08-10",
                "event_tier": "A_VERIFIED_PENDING_RELEASE", "prev_tier": "D_QUARANTINED",
                "overnight_return": "-0.3", "price_ratio_bucket": "nonstandard", "classification": "candidate_unverified"}])
    write_csv(root / MOD.SEGMENT_CSV, ["symbol", "security_id"], [])
    write_json(root / MOD.SEGMENT_JSON, {"securities": 3, "verified_lifecycle": 1, "unverified_lifecycle": 2})
    write_csv(root / MOD.SOURCE_REGISTRY,
              ["source_id", "source_name", "kind", "location", "coverage_start", "coverage_end",
               "records_estimate", "verification_role", "license_status", "sha256_manifest", "notes"],
              [{"source_id": "sector_candidate", "source_name": "sector candidate", "kind": "index_archive",
                "location": "data/staging/sector", "coverage_start": "2020", "coverage_end": "2026",
                "records_estimate": "10", "verification_role": "index_secondary", "license_status": "public_dataset",
                "sha256_manifest": "", "notes": "sector membership candidate only"}])
    write_csv(root / "quarantine/ohlcv_quarantined_2026.csv",
              ["security_id", "symbol", "trade_date", "open", "high", "low", "close", "volume", "price_basis",
               "candidate_set", "source_id", "provenance_ref", "tier", "reasons", "ato_classification", "verification_status"],
              [{"security_id": "300", "symbol": "UNV", "trade_date": "2026-01-01", "open": "1", "high": "1",
                "low": "1", "close": "1", "volume": "1", "price_basis": "raw", "candidate_set": "exception_ledger",
                "source_id": "test", "provenance_ref": "test:1", "tier": "D_QUARANTINED",
                "reasons": "missing_or_invalid_evidence", "ato_classification": "", "verification_status": "D_QUARANTINED"}])


class ScannerReferenceExportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        make_root(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def export(self, stamp="2099-01-01"):
        return MOD.export(self.root, stamp)

    def test_security_master_mapping_and_verification_flags(self):
        self.export()
        data = json.loads((self.root / "evidence/scanner_security_master_2099-01-01.json").read_text())
        self.assertEqual(data["admitted_records"], 0)
        self.assertFalse(data["production_activation"])
        self.assertEqual(data["status"], "review_only")
        by_symbol = {r["symbol"]: r for r in data["records"]}
        self.assertEqual(by_symbol["PRIM"]["evidence_tier"], "primary_nepse_notice")
        self.assertTrue(by_symbol["PRIM"]["stable_id_verified"])
        self.assertTrue(by_symbol["PRIM"]["effective_date_verified"])
        self.assertEqual(by_symbol["PRIM"]["valid_from"], "2020-01-01")
        self.assertEqual(by_symbol["PRIM"]["valid_to"], "2021-01-01")
        self.assertEqual(by_symbol["SEC"]["evidence_tier"], "secondary_notice")
        self.assertFalse(by_symbol["SEC"]["stable_id_verified"])
        self.assertFalse(by_symbol["SEC"]["effective_date_verified"])
        self.assertEqual(by_symbol["UNV"]["evidence_tier"], "unverified")
        self.assertEqual(by_symbol["UNV"]["valid_from"], "2010-01-01")
        attrs = {a["symbol"]: a for a in data["attributes"]}
        self.assertEqual(attrs["UNV"]["valid_from_basis"], "classification_trading_start_date_unverified")

    def test_corporate_actions_are_never_adjustment_or_scanner_eligible(self):
        self.export()
        data = json.loads((self.root / "evidence/scanner_corporate_actions_2099-01-01.json").read_text())
        self.assertEqual(data["candidate_count"], 3)
        self.assertEqual(data["scanner_record_count"], 0)
        self.assertEqual(data["adjustment_eligible_count"], 0)
        for cand in data["candidates"]:
            self.assertFalse(cand["adjustment_eligible"])
            self.assertFalse(cand["adjustment_factor_verified"])
            self.assertFalse(cand["scanner_record_eligible"])
        by_kind = {c["action_id"].split(":")[0]: c for c in data["candidates"]}
        self.assertEqual(by_kind["zeuton"]["ex_date_status"], "unresolved_nepali_fy_label")
        self.assertIsNone(by_kind["zeuton"]["ex_date"])
        self.assertIsNone(by_kind["zeuton"]["factor"])
        self.assertEqual(by_kind["reviewed"]["factor"], "0.9708750000")
        self.assertEqual(by_kind["suspect"]["classification"], "candidate_unverified")

    def test_bundle_adapters_artifacts_and_unavailable_states(self):
        self.export()
        bundle = json.loads((self.root / "evidence/scanner_reference_bundle_2099-01-01.json").read_text())
        self.assertEqual(bundle["admitted_records"], 0)
        self.assertFalse(bundle["production_activation"])
        statuses = {k: v.get("status") for k, v in bundle["adapters"].items()}
        self.assertEqual(statuses["security_master"], "review_only")
        self.assertEqual(statuses["corporate_actions"], "review_only")
        self.assertEqual(statuses["quarantine"], "quarantined")
        self.assertEqual(statuses["source_rights"], "review_only")
        self.assertEqual(statuses["sector_membership"], "unavailable")
        self.assertEqual(statuses["broker_identities"], "unavailable")
        self.assertEqual(statuses["historical_eligibility"], "review_only")
        self.assertEqual(statuses["release_gate"], "review_only")
        self.assertEqual(bundle["adapters"]["quarantine"]["partition_record_count"], 1)
        self.assertTrue(all(e["rights_cleared"] is False and e["admission_allowed"] is False
                            for e in bundle["adapters"]["source_rights"]["entries"]))
        self.assertFalse(bundle["adapters"]["release_gate"]["canonical_security_master_admission"])
        generated = {a["path"]: a for a in bundle["artifacts"]}
        for path in ["evidence/scanner_security_master_2099-01-01.json",
                     "evidence/scanner_corporate_actions_2099-01-01.json"]:
            self.assertIn(path, generated)
            self.assertEqual(generated[path]["sha256"],
                             hashlib.sha256((self.root / path).read_bytes()).hexdigest())

    def test_regeneration_is_deterministic(self):
        self.export()
        first_bundle = (self.root / "evidence/scanner_reference_bundle_2099-01-01.json").read_bytes()
        first_sm = (self.root / "evidence/scanner_security_master_2099-01-01.json").read_bytes()
        self.export()
        self.assertEqual(first_bundle, (self.root / "evidence/scanner_reference_bundle_2099-01-01.json").read_bytes())
        self.assertEqual(first_sm, (self.root / "evidence/scanner_security_master_2099-01-01.json").read_bytes())

    def test_validate_bundle_fails_closed_on_admission_or_activation(self):
        self.export()
        bundle = json.loads((self.root / "evidence/scanner_reference_bundle_2099-01-01.json").read_text())
        bad = dict(bundle)
        bad["admitted_records"] = 1
        with self.assertRaises(ValueError):
            MOD.validate_bundle(bad, self.root)
        bad = dict(bundle)
        bad["production_activation"] = True
        with self.assertRaises(ValueError):
            MOD.validate_bundle(bad, self.root)


if __name__ == "__main__":
    unittest.main()
