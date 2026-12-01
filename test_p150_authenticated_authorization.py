import csv
import hashlib
import importlib.util
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "p150_authenticated_authorization", ROOT / "tools" / "p150_authenticated_authorization.py")
AUTH = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUTH)


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def artifact(root, name="evidence/decision_source.json", obj=None):
    p = root / name
    write_json(p, obj or {"fixture": name})
    return {"path": name, "sha256": sha(p)}


def admission(root, **overrides):
    d = {
        "kind": "authenticated_admission_decision",
        "decision_id": "adm-1",
        "security_id": "100",
        "approved_lifecycle_interval": {"valid_from": "2020-01-01", "valid_to": "2021-01-01"},
        "evidence_ids": ["evidence/security_identity_lifecycle_master_2026-11-29.csv#100"],
        "source_artifact": artifact(root),
        "reviewer": "independent-reviewer",
        "decided_at": datetime.now(timezone.utc).isoformat(),
        "policy_version": AUTH.POLICY_VERSION,
        "permitted_use": "security_master_identity",
        "authorization": "APPROVED",
        "independent_review": True,
    }
    d.update(overrides)
    return d


def quarantine_decision(root, **overrides):
    d = {
        "kind": "quarantine_resolution_decision",
        "decision_id": "q-1",
        "independent_decision_id": "ind-q-1",
        "quarantine_key": {"security_id": "300", "symbol": "UNV", "trade_date": "2026-01-01", "price_basis": "raw"},
        "original_exception": {"exception_id": "exc-1"},
        "supporting_evidence_ids": ["evidence/quarantine_resolution_evidence.json"],
        "source_artifact": artifact(root, "evidence/quarantine_source.json"),
        "reviewer": "independent-reviewer",
        "decided_at": datetime.now(timezone.utc).isoformat(),
        "policy_version": AUTH.POLICY_VERSION,
        "permitted_use": "ohlcv_quarantine_release",
        "resolution": "RELEASE_FROM_QUARANTINE",
        "authorization": "APPROVED",
        "independent_review": True,
    }
    d.update(overrides)
    return d


class AuthenticatedAuthorizationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.root.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, admissions=None, quarantines=None):
        return AUTH.build_manifests(self.root, "2099-01-01", admissions or [], quarantines or [])

    def test_empty_inputs_emit_no_authorized_records(self):
        adm, quar = self.build()
        self.assertEqual(adm["authorized_admission_count"], 0)
        self.assertEqual(adm["admitted_records"], 0)
        self.assertEqual(quar["authorized_resolution_count"], 0)
        self.assertEqual(quar["admitted_records"], 0)
        self.assertFalse(adm["production_activation"])
        self.assertFalse(quar["production_activation"])

    def test_valid_admission_is_bound_to_exact_fields(self):
        adm, _ = self.build([admission(self.root)])
        self.assertEqual(adm["authorized_admission_count"], 1)
        item = adm["admissions"][0]
        for key in ["decision_id", "security_id", "approved_lifecycle_interval", "evidence_ids",
                    "source_artifact", "reviewer", "decided_at", "policy_version", "permitted_use"]:
            self.assertIn(key, item)
        self.assertEqual(item["permitted_use"], "security_master_identity")

    def test_forged_and_mismatched_admissions_are_rejected(self):
        cases = [
            admission(self.root, kind="release_gate_approval"),
            admission(self.root, decision_id=""),
            admission(self.root, security_id="01"),
            admission(self.root, approved_lifecycle_interval={"valid_from": "bad", "valid_to": "2021-01-01"}),
            admission(self.root, evidence_ids=[]),
            admission(self.root, reviewer=""),
            admission(self.root, decided_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat()),
            admission(self.root, policy_version="wrong"),
            admission(self.root, permitted_use="exception_ledger_tier_a_research"),
            admission(self.root, authorization="PENDING"),
            admission(self.root, independent_review=False),
            admission(self.root, revoked_at=datetime.now(timezone.utc).isoformat()),
            admission(self.root, source_artifact={"path": "evidence/missing.json", "sha256": "0" * 64}),
        ]
        adm, _ = self.build(cases)
        self.assertEqual(adm["authorized_admission_count"], 0)
        self.assertEqual(adm["rejected_admission_count"], len(cases))
        self.assertTrue(all(r["errors"] for r in adm["rejected_admissions"]))

    def test_source_hash_mismatch_is_rejected(self):
        d = admission(self.root)
        d["source_artifact"]["sha256"] = "f" * 64
        adm, _ = self.build([d])
        self.assertEqual(adm["authorized_admission_count"], 0)
        self.assertIn("source_artifact_sha256_mismatch", adm["rejected_admissions"][0]["errors"])

    def test_valid_quarantine_resolution_and_disposition_is_not_authorization(self):
        _, quar = self.build([], [quarantine_decision(self.root)])
        self.assertEqual(quar["authorized_resolution_count"], 1)
        bad = quarantine_decision(self.root, decision_id="q-2", disposition="resolved", status="approved")
        del bad["independent_decision_id"]
        del bad["source_artifact"]
        _, quar2 = self.build([], [bad])
        self.assertEqual(quar2["authorized_resolution_count"], 0)
        self.assertIn("disposition_name_is_not_authorization", quar2["rejected_resolutions"][0]["errors"])

    def test_revoked_and_superseded_decisions_do_not_authorize(self):
        adm, _ = self.build([
            admission(self.root, decision_id="revoked", revoked_at=datetime.now(timezone.utc).isoformat()),
            admission(self.root, decision_id="superseded", superseded_by="adm-2"),
        ])
        self.assertEqual(adm["authorized_admission_count"], 0)
        self.assertEqual(adm["rejected_admission_count"], 2)


if __name__ == "__main__":
    unittest.main()
