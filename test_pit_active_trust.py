import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from tools.pit_evidence_candidates import canonical, digest
from tools.pit_active_trust import review_for_consumer

class ActiveTrustTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "policy.json"
        self.anchor_dir = Path(self.tmp.name) / "independent"
        self.anchor_dir.mkdir()
        self.anchor = self.anchor_dir / "anchor.json"
        self.env = patch.dict(os.environ, {"NEPSE_PIT_TRUST_POLICY":str(self.path),
            "NEPSE_PIT_TRUST_POLICY_ANCHOR":str(self.anchor)})
        self.env.start()
        self.addCleanup(self.env.stop)
        for module in ("pit_active_trust", "pit_trusted_manifest"):
            clock = patch("tools." + module + ".datetime")
            mocked = clock.start()
            mocked.now.return_value = datetime(2024,1,4,tzinfo=timezone.utc)
            self.addCleanup(clock.stop)
        self.source = b"synthetic"
        self.row = dict(symbol="TEST",security_id="1",trade_date="2024-01-02",
            release_id="r",generation_id="g",price_basis="RAW_UNADJUSTED",
            published_at="2024-01-02T09:16:00Z",revision_published_at="2024-01-02T09:16:00Z",
            evidence_available_at="2024-01-02T09:17:00Z",retrieved_at="2024-01-02T09:18:00Z")
        self.producer = canonical(dict(schema="nepse-pit-producer/1",
            producer="synthetic-producer",source_identity="synthetic-source",
            source_commit="a"*40,document_sha256=digest(self.source),
            record_sha256=digest(canonical(self.row)),key=["TEST","1","2024-01-02"],
            release_id="r",generation_id="g",extracted_fields=self.row))
        self.review = canonical(dict(schema="nepse-pit-attestation/1",
            reviewer="synthetic-reviewer",manifest_sha256=digest(self.producer),
            decision="VERIFIED_SOURCE_EXTRACTION",reviewed_at="2024-01-03T00:00:00Z"))
        self.registry = dict(schema="nepse-pit-trust-registry/1",version=1,
            valid_from="2024-01-01T00:00:00Z",valid_until="2025-01-01T00:00:00Z",
            approved_pairs=[dict(manifest_sha256=digest(self.producer),review_sha256=digest(self.review),
              producer="synthetic-producer",source_identity="synthetic-source",reviewer="synthetic-reviewer",
              valid_from="2024-01-01T00:00:00Z",valid_until="2025-01-01T00:00:00Z")])
        self.policy = dict(schema="nepse-pit-active-policy/1",active_version=1,minimum_version=1,policy_epoch=0,
            revoked_versions=[],revoked_digests=[],revoked_reviewers=[],revoked_review_digests=[])
        self.publish()
    def publish(self):
        raw = canonical(self.registry)
        pin = digest(raw)
        (self.path.parent / ("registry-"+pin+".json")).write_bytes(raw)
        self.policy["active_sha256"] = pin
        self.policy["policy_epoch"] += 1
        self.path.write_bytes(canonical(self.policy))
        self.anchor.write_bytes(canonical(dict(schema="nepse-pit-policy-anchor/1",
            policy_epoch=self.policy["policy_epoch"],policy_sha256=digest(self.path.read_bytes()))))
    def check(self):
        # Existing PIT candidate verification is independently tested; isolate the
        # new trust boundary while exercising real producer authentication.
        with patch("tools.pit_evidence_candidates.validate",return_value={"status":"PIT_REVIEW_CANDIDATE"}):
            return review_for_consumer(self.row,self.source,b"fixture","fixture",
                self.producer,self.review,"2024-01-02T09:18:00Z","r","g")
    def test_active_digest_and_no_admission(self):
        result=self.check()
        self.assertEqual(result["status"],"AUTHENTICATED_REVIEW_ONLY")
        self.assertEqual(result["active_registry_sha256"],self.policy["active_sha256"])
        self.assertFalse(result["certification_eligible"])
        self.assertFalse(result["backtest_eligible"])
    def test_missing_policy(self):
        self.path.unlink()
        self.assertEqual(self.check()["status"],"RESTRICTED")
    def test_revoked_registry(self):
        self.policy["revoked_versions"]=[1]
        self.publish()
        self.assertEqual(self.check()["reason"],"registry_revoked")
    def test_revoked_reviewer_after_success(self):
        self.assertEqual(self.check()["status"],"AUTHENTICATED_REVIEW_ONLY")
        self.policy["revoked_reviewers"]=["SYNTHETIC-REVIEWER"]
        self.publish()
        self.assertEqual(self.check()["reason"],"reviewer_revoked")
    def test_rotation_and_rollback(self):
        old=self.policy["active_sha256"]
        self.registry["version"]=2
        self.policy.update(active_version=2,minimum_version=2,revoked_digests=[old])
        self.publish()
        self.assertEqual(self.check()["active_registry_version"],2)
        self.policy.update(active_version=1,active_sha256=old)
        self.path.write_bytes(canonical(self.policy))
        self.assertEqual(self.check()["reason"],"manifest_digest_mismatch")
    def test_expired_registry(self):
        self.registry["valid_until"]="2024-01-04T00:00:00Z"
        self.publish()
        self.assertEqual(self.check()["reason"],"registry_window")
    def test_revoked_review_digest(self):
        self.policy["revoked_review_digests"]=[digest(self.review)]
        self.publish()
        self.assertEqual(self.check()["reason"],"review_authorization_revoked")
    def test_no_caller_anchor(self):
        with self.assertRaises(TypeError):
            review_for_consumer(self.row,self.source,b"x","x",self.producer,self.review,
                "2024-01-02T09:18:00Z","r","g",registry_pin="forged")

    def test_missing_anchor(self):
        self.anchor.unlink()
        self.assertEqual(self.check()["status"], "RESTRICTED")

    def test_unauthorized_policy_replacement(self):
        self.policy["revoked_reviewers"] = ["synthetic-reviewer"]
        self.publish()
        self.policy["revoked_reviewers"] = []
        self.path.write_bytes(canonical(self.policy))
        self.assertEqual(self.check()["reason"], "manifest_digest_mismatch")

    def test_policy_rollback_after_new_anchor(self):
        old = self.path.read_bytes()
        self.policy["revoked_reviewers"] = ["synthetic-reviewer"]
        self.publish()
        self.path.write_bytes(old)
        self.assertEqual(self.check()["reason"], "manifest_digest_mismatch")

    def test_epoch_mismatch(self):
        a = json.loads(self.anchor.read_bytes())
        a["policy_epoch"] += 1
        self.anchor.write_bytes(canonical(a))
        self.assertEqual(self.check()["reason"], "policy_epoch_mismatch")

    def test_anchor_same_directory_rejected(self):
        with patch.dict(os.environ, {"NEPSE_PIT_TRUST_POLICY_ANCHOR":str(self.path.parent / "anchor.json")}):
            self.assertEqual(self.check()["reason"], "policy_anchor_not_separated")

    def test_concurrent_revocation(self):
        from tools.pit_active_trust import certification_review as actual
        def rotate(*args):
            result = actual(*args)
            self.policy["revoked_reviewers"] = ["synthetic-reviewer"]
            self.publish()
            return result
        with patch("tools.pit_active_trust.certification_review",side_effect=rotate):
            self.assertEqual(self.check()["reason"], "trust_policy_changed")

    def test_registry_tampering(self):
        pin = self.policy["active_sha256"]
        (self.path.parent / ("registry-"+pin+".json")).write_bytes(b"tampered")
        self.assertEqual(self.check()["reason"], "manifest_digest_mismatch")

    def test_malformed_revocation_lists(self):
        for field, invalid in (("revoked_reviewers","synthetic-reviewer"),
                               ("revoked_versions",[True]),
                               ("revoked_digests",["not-a-digest"]),
                               ("revoked_review_digests",{})):
            with self.subTest(field=field):
                previous = self.policy[field]
                self.policy[field] = invalid
                self.publish()
                self.assertEqual(self.check()["reason"],"invalid_"+field)
                self.policy[field] = previous

    def test_exact_noncanonical_policy_digest(self):
        raw = json.dumps(self.policy, indent=2).encode()
        self.path.write_bytes(raw)
        anchor = json.loads(self.anchor.read_bytes())
        anchor["policy_sha256"] = digest(raw)
        self.anchor.write_bytes(canonical(anchor))
        result = self.check()
        self.assertEqual(result["status"],"AUTHENTICATED_REVIEW_ONLY")
        self.assertEqual(result["active_policy_sha256"],digest(raw))

    def test_excessively_nested_review(self):
        self.review = b"["*5000+b"0"+b"]"*5000
        result=self.check()
        self.assertEqual(result["status"],"RESTRICTED")
        self.assertEqual(result["reason"],"excessive_json_nesting")
