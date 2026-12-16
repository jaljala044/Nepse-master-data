import copy
import unittest
from tools.p309_consensus_correction_staging import sha256_obj, validate_blocked_payload


class BlockedPayloadTests(unittest.TestCase):
    def setUp(self):
        self.payload = dict(gap_id="G1", symbol="TEST", trade_date="2016-01-01",
                            security_id="1", chronology_status="ORDER_INDEPENDENT_FIELDS_ONLY",
                            ca_readiness="NOT_READY", record_status="RESEARCH_TIER_NOT_CANONICAL",
                            fields={k: dict(proposed_value=None, status="BLOCKED_INSUFFICIENT_EVIDENCE",
                                            basis="CONTROL_SINGLE_SOURCE_RESEARCH",
                                            ca_flag=("RAW_BASIS_CA_NOT_READY_REVIEW_REQUIRED"
                                                     if k in ("open", "high", "low", "close")
                                                     else "NOT_APPLICABLE"))
                                    for k in ("open", "high", "low", "close", "volume", "turnover")})
        self.request = {k: self.payload[k] for k in ("gap_id", "symbol", "trade_date", "security_id")}
        self.request["request_id"] = "P309-AR-" + self.payload["gap_id"].split("-", 2)[-1]
        self.request["blocked_fields"] = "|".join(self.payload["fields"])

    def check(self, payload, rehash=True):
        request = dict(self.request, proposed_record_sha256=sha256_obj(self.payload))
        if rehash:
            request["proposed_record_sha256"] = sha256_obj(payload)
        return validate_blocked_payload(request, payload)

    def test_valid_blocked_payload(self):
        self.assertEqual(self.check(self.payload), [])

    def test_rehashed_actionable_values(self):
        for field in self.payload["fields"]:
            for value in (0, False, "560", 560):
                with self.subTest(field=field, value=value):
                    p = copy.deepcopy(self.payload)
                    p["fields"][field]["proposed_value"] = value
                    self.assertIn("actionable value in blocked payload", self.check(p))

    def test_missing_field(self):
        p = copy.deepcopy(self.payload)
        del p["fields"]["volume"]
        self.assertIn("invalid field coverage", self.check(p))

    def test_extra_field_key(self):
        p = copy.deepcopy(self.payload)
        p["fields"]["volume"]["alternate_value"] = 560
        self.assertIn("invalid blocked field schema", self.check(p))

    def test_status_promotion(self):
        p = copy.deepcopy(self.payload)
        p["fields"]["volume"]["status"] = "PROPOSED_PENDING_REVIEW"
        self.assertIn("invalid blocked field status", self.check(p))

    def test_record_promotion(self):
        p = dict(self.payload, record_status="CANONICAL")
        self.assertIn("invalid record status", self.check(p))

    def test_identity_replay(self):
        for key in ("gap_id", "symbol", "trade_date", "security_id"):
            p = dict(self.payload, **{key: "different"})
            self.assertIn("payload identity mismatch", self.check(p))

    def test_hash_mismatch(self):
        p = dict(self.payload, ca_readiness="READY")
        self.assertIn("payload hash mismatch", self.check(p, rehash=False))

    def test_ca_readiness_promotion(self):
        p = dict(self.payload, ca_readiness="READY")
        self.assertIn("invalid CA readiness", self.check(p))

    def test_price_field_ca_flag_removal(self):
        p = copy.deepcopy(self.payload)
        p["fields"]["open"]["ca_flag"] = "NOT_APPLICABLE"
        self.assertIn("invalid CA flag", self.check(p))

    def test_request_id_mismatch(self):
        self.request["request_id"] = "P309-AR-WRONG"
        self.assertIn("request ID mismatch", self.check(self.payload))

    def test_missing_blocked_marker(self):
        self.request["blocked_fields"] = "volume"
        self.assertIn("blocked field coverage mismatch", self.check(self.payload))

    def test_chronology_promotion(self):
        p = dict(self.payload, chronology_status="VERIFIED")
        self.assertIn("invalid chronology status", self.check(p))


if __name__ == "__main__":
    unittest.main()
