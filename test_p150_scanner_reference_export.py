import csv
import hashlib
import importlib.util
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "export_scanner_reference_bundle", ROOT / "tools" / "export_scanner_reference_bundle.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)
SPEC2 = importlib.util.spec_from_file_location(
    "p150_authenticated_authorization", ROOT / "tools" / "p150_authenticated_authorization.py")
AUTH = importlib.util.module_from_spec(SPEC2)
SPEC2.loader.exec_module(AUTH)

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


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


APPROVAL_KEY = b"test-approval-key-32bytes!!"


def write_authority_registry(root):
    write_json(root / AUTH.AUTHORITY_REGISTRY, {"authorities": [{
        "authority_id": "test-authority", "key_id": "test-key", "status": "active",
        "policy_versions": [AUTH.POLICY_VERSION], "permitted_uses": ["*"],
    }]})


def sign_approval(kind, bound):
    return {"authority_id": "test-authority", "key_id": "test-key",
            "signature": AUTH.sign_approval(kind, bound, APPROVAL_KEY, "test-authority", "test-key")}


def admission_bound(d):
    interval = d["approved_lifecycle_interval"]
    return {
        "decision_id": d["decision_id"].strip(), "security_id": d["security_id"], "symbol": d["symbol"].strip().upper(),
        "approved_lifecycle_interval": {"valid_from": interval["valid_from"], "valid_to": interval.get("valid_to") or None},
        "evidence_ids": sorted(set(d["evidence_ids"])), "source_artifact": d["source_artifact"],
        "reviewer": d["reviewer"].strip(), "decided_at": d["decided_at"], "policy_version": AUTH.POLICY_VERSION,
        "permitted_use": d["permitted_use"], "authorization": "APPROVED", "independent_review": True,
    }


def quarantine_bound(d):
    return {
        "decision_id": d["decision_id"].strip(), "independent_decision_id": d["independent_decision_id"].strip(),
        "quarantine_key": {"security_id": d["quarantine_key"]["security_id"], "symbol": d["quarantine_key"]["symbol"].strip().upper(),
                           "trade_date": d["quarantine_key"]["trade_date"], "price_basis": d["quarantine_key"]["price_basis"].strip()},
        "original_exception": d["original_exception"], "supporting_evidence_ids": sorted(set(d["supporting_evidence_ids"])),
        "source_artifact": d["source_artifact"], "reviewer": d["reviewer"].strip(), "decided_at": d["decided_at"],
        "policy_version": AUTH.POLICY_VERSION, "permitted_use": d["permitted_use"], "resolution": "RELEASE_FROM_QUARANTINE",
        "authorization": "APPROVED", "independent_review": True,
    }


def make_root(root):
    write_authority_registry(root)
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


def valid_admission(root, use="security_master_identity", sid="100", symbol="PRIM", vf="2020-01-01", vt="2021-01-01", decision_id="dec-1"):
    source = root / "evidence" / "admission_source.json"
    write_json(source, {"fixture": "synthetic_authorized_decision"})
    d = {
        "kind": "authenticated_admission_decision",
        "decision_id": decision_id,
        "security_id": sid,
        "symbol": symbol,
        "approved_lifecycle_interval": {"valid_from": vf, "valid_to": vt},
        "evidence_ids": ["evidence/security_identity_lifecycle_master_2026-11-29.csv#PRIM"],
        "source_artifact": {"path": "evidence/admission_source.json", "sha256": sha(source)},
        "reviewer": "independent-reviewer",
        "decided_at": datetime.now(timezone.utc).isoformat(),
        "policy_version": AUTH.POLICY_VERSION,
        "permitted_use": use,
        "authorization": "APPROVED",
        "independent_review": True,
    }
    d["approval"] = sign_approval(AUTH.ADMISSION_KIND, admission_bound(d))
    return d


def valid_quarantine(root):
    source = root / "evidence" / "quarantine_source.json"
    write_json(source, {"fixture": "synthetic_quarantine_resolution"})
    d = {
        "kind": "quarantine_resolution_decision",
        "decision_id": "qdec-1",
        "independent_decision_id": "independent-qdec-1",
        "quarantine_key": {"security_id": "300", "symbol": "UNV", "trade_date": "2026-01-01", "price_basis": "raw"},
        "original_exception": {"exception_id": "exc-1", "evidence_ref": "quarantine/ohlcv_quarantined_2026.csv#1"},
        "supporting_evidence_ids": ["evidence/p0_841_quarantined_ohlcv_investigation_2026-11-30.json"],
        "source_artifact": {"path": "evidence/quarantine_source.json", "sha256": sha(source)},
        "reviewer": "independent-reviewer",
        "decided_at": datetime.now(timezone.utc).isoformat(),
        "policy_version": AUTH.POLICY_VERSION,
        "permitted_use": "ohlcv_quarantine_release",
        "resolution": "RELEASE_FROM_QUARANTINE",
        "authorization": "APPROVED",
        "independent_review": True,
    }
    d["approval"] = sign_approval(AUTH.QUARANTINE_KIND, quarantine_bound(d))
    return d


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
        self.assertEqual(data["rejected_count"], 0)
        by_symbol = {r["symbol"]: r for r in data["records"]}
        self.assertEqual(by_symbol["PRIM"]["evidence_tier"], "primary_nepse_notice")
        self.assertFalse(by_symbol["PRIM"]["stable_id_verified"])
        self.assertFalse(by_symbol["PRIM"]["effective_date_verified"])
        self.assertEqual(by_symbol["PRIM"]["valid_from"], "2020-01-01")
        self.assertEqual(by_symbol["PRIM"]["valid_to"], "2021-01-01")
        attrs = {a["symbol"]: a for a in data["attributes"]}
        self.assertEqual(attrs["PRIM"]["identity_evidence_classification"], "primary_notice")
        self.assertFalse(attrs["PRIM"]["production_authorized"])
        self.assertEqual(attrs["UNV"]["valid_from_basis"], "classification_trading_start_date_unverified")
        self.assertEqual(attrs["UNV"]["established_first_executed_trade_date"], "")

    def test_authenticated_admission_binds_verification_flags(self):
        AUTH.export(self.root, "2099-01-01", [valid_admission(self.root)], approval_key=APPROVAL_KEY)
        self.export()
        data = json.loads((self.root / "evidence/scanner_security_master_2099-01-01.json").read_text())
        by_symbol = {r["symbol"]: r for r in data["records"]}
        self.assertTrue(by_symbol["PRIM"]["stable_id_verified"])
        self.assertTrue(by_symbol["PRIM"]["effective_date_verified"])
        self.assertFalse(by_symbol["SEC"]["stable_id_verified"])
        attrs = {a["symbol"]: a for a in data["attributes"]}
        self.assertEqual(attrs["PRIM"]["admission_decision_id"], "dec-1")
        self.assertEqual(attrs["PRIM"]["permitted_use"], "security_master_identity")

    def test_admission_cannot_transfer_across_identity_symbol_or_interval(self):
        admissions = [
            valid_admission(self.root, sid="100", symbol="OTHER", decision_id="dec-other-symbol"),
            valid_admission(self.root, sid="200", symbol="PRIM", decision_id="dec-other-id"),
            valid_admission(self.root, sid="100", symbol="PRIM", vf="2022-01-01", vt="2023-01-01", decision_id="dec-other-interval"),
        ]
        AUTH.export(self.root, "2099-01-01", admissions, approval_key=APPROVAL_KEY)
        self.export()
        manifest = json.loads((self.root / "evidence/authenticated_admission_manifest_2099-01-01.json").read_text())
        self.assertEqual(manifest["authorized_admission_count"], 3)
        data = json.loads((self.root / "evidence/scanner_security_master_2099-01-01.json").read_text())
        by_symbol = {r["symbol"]: r for r in data["records"]}
        self.assertFalse(by_symbol["PRIM"]["stable_id_verified"])
        self.assertFalse(by_symbol["PRIM"]["effective_date_verified"])
        attrs = {a["symbol"]: a for a in data["attributes"]}
        self.assertEqual(attrs["PRIM"]["admission_decision_id"], "")
        self.assertFalse(attrs["PRIM"]["production_authorized"])

    def test_malformed_and_conflicting_lifecycle_dates_are_rejected(self):
        write_csv(self.root / MOD.SECURITY_MASTER_CSV, MASTER_HEADER, [
            {"security_id": "100", "symbol": "BAD", "isin": "", "instrument_type": "equity",
             "permitted_to_trade": "Y", "active_status": "A", "classification_trading_start_date": "2020-01-01",
             "lifecycle_valid_from": "not-a-date", "lifecycle_valid_to": "2021-01-01",
             "lifecycle_evidence_status": "unverified", "lifecycle_evidence_uri": "",
             "first_executed_trade_date": "", "lifecycle_event_count": "0"},
            {"security_id": "100", "symbol": "DUP", "isin": "", "instrument_type": "equity",
             "permitted_to_trade": "Y", "active_status": "A", "classification_trading_start_date": "2020-01-01",
             "lifecycle_valid_from": "2020-01-01", "lifecycle_valid_to": "2020-06-01",
             "lifecycle_evidence_status": "unverified", "lifecycle_evidence_uri": "",
             "first_executed_trade_date": "", "lifecycle_event_count": "0"},
        ])
        self.export()
        data = json.loads((self.root / "evidence/scanner_security_master_2099-01-01.json").read_text())
        self.assertEqual(data["record_count"], 0)
        self.assertEqual(data["rejected_count"], 2)
        self.assertTrue(all(r["reasons"] for r in data["rejected_records"]))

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
            self.assertFalse(cand["identity_verified"])
            self.assertFalse(cand["production_authorized"])
        by_kind = {c["action_id"].split(":")[0]: c for c in data["candidates"]}
        self.assertEqual(by_kind["zeuton"]["ex_date_status"], "unresolved_nepali_fy_label")
        self.assertIsNone(by_kind["zeuton"]["ex_date"])
        self.assertEqual(by_kind["zeuton"]["identity_resolution_status"], "unresolved_missing_symbol_or_effective_date")
        self.assertEqual(by_kind["reviewed"]["identity_resolution_status"], "resolved_effective_dated_unverified")
        self.assertEqual(by_kind["reviewed"]["security_id"], "200")
        self.assertEqual(by_kind["suspect"]["security_id"], "300")

    def test_bundle_adapters_artifacts_and_unavailable_states(self):
        AUTH.export(self.root, "2099-01-01")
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
        self.assertEqual(statuses["authenticated_admission"], "NO_AUTHORIZED_ADMISSIONS")
        self.assertEqual(statuses["quarantine_resolution"], "NO_AUTHORIZED_RESOLUTIONS")
        self.assertEqual(bundle["adapters"]["quarantine"]["partition_record_count"], 1)
        self.assertTrue(all(e["rights_cleared"] is False and e["admission_allowed"] is False
                            for e in bundle["adapters"]["source_rights"]["entries"]))
        self.assertFalse(bundle["adapters"]["release_gate"]["canonical_security_master_admission"])
        generated = {a["path"]: a for a in bundle["artifacts"]}
        for path in ["evidence/scanner_security_master_2099-01-01.json",
                     "evidence/scanner_corporate_actions_2099-01-01.json",
                     "evidence/authenticated_admission_manifest_2099-01-01.json",
                     "evidence/quarantine_resolution_manifest_2099-01-01.json"]:
            self.assertIn(path, generated)
            self.assertEqual(generated[path]["sha256"], sha(self.root / path))

    def test_quarantine_resolution_manifest_does_not_release_without_decision(self):
        AUTH.export(self.root, "2099-01-01")
        manifest = json.loads((self.root / "evidence/quarantine_resolution_manifest_2099-01-01.json").read_text())
        self.assertEqual(manifest["authorized_resolution_count"], 0)
        self.assertEqual(manifest["resolutions"], [])
        self.assertEqual(manifest["admitted_records"], 0)
        bundle = MOD.export(self.root, "2099-01-01")
        data = json.loads((self.root / bundle["bundle"]).read_text()) if isinstance(bundle, dict) and "bundle" in bundle else None

    def test_regeneration_is_deterministic(self):
        AUTH.export(self.root, "2099-01-01")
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
        bad = json.loads(json.dumps(bundle))
        bad["adapters"]["security_master"]["records"][0]["stable_id_verified"] = True
        bad["adapters"]["security_master"]["records"][0]["effective_date_verified"] = True
        with self.assertRaises(ValueError):
            MOD.validate_bundle(bad, self.root)


if __name__ == "__main__":
    unittest.main()
