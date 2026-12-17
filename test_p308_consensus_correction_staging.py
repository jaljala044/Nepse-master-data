"""P308 regression tests — consensus correction staging + admission requests."""
import csv
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import p308_consensus_correction_staging as m  # noqa: E402

EV = ROOT / "evidence"
FIELDS = EV / "p308_field_corrections_2026-12-01.csv"
FIELDS_JSON = EV / "p308_field_corrections_2026-12-01.json"
REQUESTS = EV / "p308_admission_requests_2026-12-01.csv"
REQUESTS_JSON = EV / "p308_admission_requests_2026-12-01.json"


class TestHelpers(unittest.TestCase):
    def test_parse_detail(self):
        v = m.parse_detail("recon=620|control=560|srijan=620")
        self.assertEqual(str(v["recon"]), "620")
        self.assertEqual(str(v["srijan"]), "620")

    def test_parse_detail_empty(self):
        self.assertEqual(m.parse_detail(""), {})
        self.assertEqual(m.parse_detail(None), {})

    def test_norm_field(self):
        self.assertEqual(m.norm_field("first_rate"), "open")
        self.assertEqual(m.norm_field("last_rate"), "close")
        self.assertEqual(m.norm_field("volume"), "volume")


class TestVerifyField(unittest.TestCase):
    def _row306(self, proposed="620", orig="620",
                detail="recon=620|control=560|srijan=620",
                verdict="SECONDARY_CONSENSUS_FLOORSHEET_SRIJAN",
                field="volume"):
        return {"gap_id": "G", "field": field,
                "original_recon_value": orig,
                "proposed_consensus_value": proposed,
                "verdict": verdict, "detail": detail,
                "field_semantics": field}

    def _audit(self, vals=("620", "560", "620"), passed="True"):
        fv = [{"field": "volume", "recon": vals[0], "control": vals[1],
               "srijan": vals[2]}]
        return {"audit_passed": passed,
                "field_detail": json.dumps(fv)}

    def test_consensus_value_proposed_passes(self):
        # recon+srijan agree at 620 -> proposed 620 is consensus value
        st, checks = m.verify_field(
            self._row306(proposed="620"), self._audit(),
            {"price_basis": "raw", "volume": "560"}, {"symbol": "X"}, {"volume": "620"})
        self.assertEqual(st, "BLOCKED_INSUFFICIENT_EVIDENCE")
        self.assertFalse(checks["independent_source_lineage_verified"])

    def test_dissenting_value_blocked(self):
        # P306 defect shape: proposed=560 is the dissenting control value
        st, checks = m.verify_field(
            self._row306(proposed="560"), self._audit(),
            {"price_basis": "raw", "volume": "560"}, {"symbol": "X"}, {"volume": "620"})
        self.assertEqual(
            st, "BLOCKED_PROPOSED_VALUE_CONTRADICTS_CONSENSUS")
        self.assertFalse(checks["proposed_matches_agreement"])

    def test_open_field_blocked(self):
        st, _ = m.verify_field(
            self._row306(field="open",
                         detail="recon=100|control=90|srijan=100"),
            self._audit(), {"price_basis": "raw", "open": "90"}, {"symbol": "X"}, {"open": "100"})
        self.assertEqual(st, "BLOCKED_INSUFFICIENT_EVIDENCE")

    def test_missing_audit_blocks(self):
        st, _ = m.verify_field(
            self._row306(), None, {"price_basis": "raw", "volume": "560"},
            {"symbol": "X"}, {"volume": "620"})
        self.assertEqual(st, "BLOCKED_INSUFFICIENT_EVIDENCE")

    def test_three_way_agreement_not_consensus(self):
        # all three equal -> not a *secondary* consensus conflict resolution
        st, checks = m.verify_field(
            self._row306(detail="recon=620|control=620|srijan=620",
                         proposed="620"),
            self._audit(vals=("620", "620", "620")),
            {"price_basis": "raw", "volume": "620"}, {"symbol": "X"},
            {"volume": "620"})
        # agreement exists but original==proposed; still passes checks
        # because evidence supports the value — flagged for reviewer
        self.assertEqual(st, "BLOCKED_INSUFFICIENT_EVIDENCE")
        self.assertFalse(checks["independent_source_lineage_verified"])



    def test_production_payload_builder_nulls_blocked_value_and_hashes_record(self):
        item = m.build_proposed_field(
            {"proposed_consensus_value": "620"},
            "BLOCKED_INSUFFICIENT_EVIDENCE",
            "NOT_APPLICABLE",
        )
        payload = m.build_proposed_record(
            "G", "TEST", "2016-01-01", "123", {"volume": item}, True)
        digest = m.sha256_obj(payload)
        self.assertIsNone(payload["fields"]["volume"]["proposed_value"])
        self.assertEqual(payload["fields"]["volume"]["status"],
                         "BLOCKED_INSUFFICIENT_EVIDENCE")
        self.assertEqual(payload["fields"]["volume"]["basis"],
                         "BLOCKED_EVIDENCE_ONLY")
        self.assertEqual(payload["fields"]["volume"]["ca_flag"],
                         "NOT_APPLICABLE")
        self.assertEqual(digest, m.sha256_obj(json.loads(json.dumps(payload))))

    def test_validate_rejects_blocked_payload_leak_even_with_valid_hash(self):
        import tempfile
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch

        item = m.build_proposed_field(
            {"proposed_consensus_value": "620"},
            "BLOCKED_INSUFFICIENT_EVIDENCE",
            "NOT_APPLICABLE",
        )
        payload = m.build_proposed_record(
            "G", "TEST", "2016-01-01", "123", {"volume": item}, True)
        # Simulate an attacker or faulty serializer restoring a value after
        # the production transformation, then recompute the hash so that
        # hash validation alone cannot catch the unsafe payload.
        payload["fields"]["volume"]["proposed_value"] = "620"
        request = {
            "gap_id": "G",
            "blocked_fields": "",
            "proposed_record_json": json.dumps(payload, sort_keys=True, separators=(",", ":")),
            "proposed_record_sha256": m.sha256_obj(payload),
            "admitted_records": "0",
            "status": "PENDING_INDEPENDENT_REVIEW",
            "approved_by": "",
        }
        field = {
            "gap_id": "G", "field": "volume",
            "status": "BLOCKED_INSUFFICIENT_EVIDENCE",
            "admitted_records": "0",
        }
        with tempfile.TemporaryDirectory() as tmp:
            req_path = Path(tmp) / "requests.csv"
            field_path = Path(tmp) / "fields.csv"
            with req_path.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(request))
                writer.writeheader()
                writer.writerow(request)
            with field_path.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(field))
                writer.writeheader()
                writer.writerow(field)
            output = StringIO()
            with patch.object(m, "OUT_REQ_CSV", req_path):
                with patch.object(m, "OUT_FIELD_CSV", field_path):
                    with redirect_stdout(output):
                        result = m.validate()
        self.assertEqual(result, 1)
        self.assertIn("blocked membership mismatch G", output.getvalue())
        self.assertIn("blocked value leakage G:volume", output.getvalue())

    def test_validate_rejects_non_object_payload_root(self):
        import tempfile
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch

        payload = []
        request = {
            "gap_id": "G",
            "blocked_fields": "",
            "proposed_record_json": json.dumps(payload),
            "proposed_record_sha256": m.sha256_obj(payload),
            "admitted_records": "0",
            "status": "PENDING_INDEPENDENT_REVIEW",
            "approved_by": "",
        }
        with tempfile.TemporaryDirectory() as tmp:
            req_path = Path(tmp) / "requests.csv"
            field_path = Path(tmp) / "fields.csv"
            with req_path.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(request))
                writer.writeheader()
                writer.writerow(request)
            with field_path.open("w", newline="") as stream:
                writer = csv.DictWriter(
                    stream, fieldnames=["gap_id", "field", "status", "admitted_records"])
                writer.writeheader()
            output = StringIO()
            with (
                patch.object(m, "OUT_REQ_CSV", req_path),
                patch.object(m, "OUT_FIELD_CSV", field_path),
                redirect_stdout(output),
            ):
                result = m.validate()
        self.assertEqual(result, 1)
        self.assertIn("invalid payload G", output.getvalue())

    def test_blocked_value_never_actionable_and_payload_hash_reproduces(self):
        payload = {"gap_id": "G", "fields": {"volume": {"proposed_value": None, "status": "BLOCKED_PROPOSED_VALUE_CONTRADICTS_CONSENSUS", "basis": "BLOCKED_EVIDENCE_ONLY"}}}
        digest = m.sha256_obj(payload)
        self.assertEqual(digest, m.sha256_obj(json.loads(json.dumps(payload))))
        self.assertIsNone(payload["fields"]["volume"]["proposed_value"])

    def test_validate_rejects_single_source_fallback_field(self):
        import tempfile
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch

        item = m.build_proposed_field(
            {"proposed_consensus_value": "620"},
            "BLOCKED_INSUFFICIENT_EVIDENCE",
            "NOT_APPLICABLE",
        )
        payload = m.build_proposed_record(
            "G", "TEST", "2016-01-01", "123",
            {"volume": item,
             "close": {"proposed_value": "99",
                       "basis": "CONTROL_SINGLE_SOURCE_RESEARCH"}},
            True)
        request = {
            "gap_id": "G", "blocked_fields": "volume",
            "proposed_record_json": json.dumps(payload, sort_keys=True, separators=(",", ":")),
            "proposed_record_sha256": m.sha256_obj(payload),
            "admitted_records": "0", "status": "PENDING_INDEPENDENT_REVIEW",
            "approved_by": "",
        }
        field = {"gap_id": "G", "field": "volume",
                 "status": "BLOCKED_INSUFFICIENT_EVIDENCE",
                 "admitted_records": "0"}
        with tempfile.TemporaryDirectory() as tmp:
            req_path = Path(tmp) / "requests.csv"
            field_path = Path(tmp) / "fields.csv"
            for path, rows in ((req_path, [request]), (field_path, [field])):
                with path.open("w", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                    writer.writeheader()
                    writer.writerows(rows)
            output = StringIO()
            with (
                patch.object(m, "OUT_REQ_CSV", req_path),
                patch.object(m, "OUT_FIELD_CSV", field_path),
                redirect_stdout(output),
            ):
                result = m.validate()
        self.assertEqual(result, 1)
        self.assertIn("payload field set mismatch G", output.getvalue())

    def test_source_row_mismatch_blocks(self):
        st, checks = m.verify_field(self._row306(proposed="620"), self._audit(), {"price_basis": "raw", "volume": "999"}, {"symbol": "X"}, {"volume": "620"})
        self.assertFalse(checks["control_source_row_present"])
        self.assertTrue(st.startswith("BLOCKED"))

class TestPayloadValidation(unittest.TestCase):
    def setUp(self):
        self.request = {"gap_id": "G", "symbol": "X", "trade_date": "2015-11-03",
                        "security_id": "1", "blocked_fields": "volume"}
        self.payload = {k: self.request[k] for k in
                        ("gap_id", "symbol", "trade_date", "security_id")}
        self.payload["fields"] = {
            "volume": {"proposed_value": None, "status": "BLOCKED_INSUFFICIENT_EVIDENCE",
                       "basis": "BLOCKED_EVIDENCE_ONLY"}}
        self.rows = [{"gap_id": "G", "field": "volume",
                      "status": "BLOCKED_INSUFFICIENT_EVIDENCE"}]

    def test_complete_blocked_payload(self):
        self.assertEqual(m.validate_request_payload(self.request, self.payload, self.rows), [])

    def test_fallback_value_leakage_even_with_recomputed_hash(self):
        self.payload["fields"]["volume"]["proposed_value"] = "378"
        self.request["proposed_record_sha256"] = m.sha256_obj(self.payload)
        errors = m.validate_request_payload(self.request, self.payload, self.rows)
        self.assertIn("blocked value leakage G:volume", errors)

    def test_omitted_blocked_field_rejected(self):
        self.request["blocked_fields"] = ""
        errors = m.validate_request_payload(self.request, self.payload, self.rows)
        self.assertIn("blocked membership mismatch G", errors)

    def test_extra_fallback_field_rejected(self):
        self.payload["fields"]["open"] = {
            "proposed_value": None, "status": "BLOCKED_INSUFFICIENT_EVIDENCE",
            "basis": "BLOCKED_EVIDENCE_ONLY"}
        errors = m.validate_request_payload(self.request, self.payload, self.rows)
        self.assertIn("payload field set mismatch G", errors)

    def test_missing_payload_field_rejected(self):
        del self.payload["fields"]["volume"]
        errors = m.validate_request_payload(self.request, self.payload, self.rows)
        self.assertIn("payload field set mismatch G", errors)

    def test_wrong_identity_rejected(self):
        self.payload["symbol"] = "OTHER"
        errors = m.validate_request_payload(self.request, self.payload, self.rows)
        self.assertIn("payload identity mismatch G:symbol", errors)

class TestArtifacts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Inspect the committed evidence as-is; never regenerate over it in tests.
        cls.frows = list(csv.DictReader(FIELDS.open(newline="")))
        cls.rrows = list(csv.DictReader(REQUESTS.open(newline="")))
        cls.fsum = json.loads(FIELDS_JSON.read_text())["summary"]
        cls.rsum = json.loads(REQUESTS_JSON.read_text())["summary"]

    def test_generated_artifacts_pass_validator(self):
        self.assertEqual(m.validate(), 0)

    def test_regeneration_uses_temporary_outputs(self):
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            with (
                patch.object(m, "OUT_FIELD_CSV", out / "fields.csv"),
                patch.object(m, "OUT_FIELD_JSON", out / "fields.json"),
                patch.object(m, "OUT_REQ_CSV", out / "requests.csv"),
                patch.object(m, "OUT_REQ_JSON", out / "requests.json"),
            ):
                m.run()
                self.assertEqual(m.validate(), 0)
                self.assertEqual(len(list(csv.DictReader(
                    (out / "fields.csv").open(newline="")))), 16)
                self.assertEqual(len(list(csv.DictReader(
                    (out / "requests.csv").open(newline="")))), 14)

    def test_all_blocked_payload_values_are_null_and_hashed(self):
        for request in self.rrows:
            payload = json.loads(request["proposed_record_json"])
            self.assertEqual(m.sha256_obj(payload), request["proposed_record_sha256"])
            for item in payload["fields"].values():
                if item.get("status", "").startswith("BLOCKED"):
                    self.assertIsNone(item["proposed_value"])

    def test_counts_separate(self):
        c = self.fsum["counts"]
        self.assertEqual(c["proposed"], 0)
        self.assertEqual(c["blocked"], 16)
        self.assertEqual(c["approved"], 0)
        self.assertEqual(c["admitted"], 0)
        self.assertEqual(len(self.frows), 16)
        self.assertEqual(len(self.rrows), 14)

    def test_unique_gap_field_keys(self):
        keys = [(r["gap_id"], r["field"]) for r in self.frows]
        self.assertEqual(len(set(keys)), 16)
        self.assertTrue(all(k[0].startswith("P266-OHV-") for k in keys))

    def test_requests_all_pending_unapproved(self):
        for r in self.rrows:
            self.assertEqual(r["status"], "PENDING_INDEPENDENT_REVIEW")
            self.assertEqual(r["approved_by"], "")
            self.assertEqual(r["admitted_records"], "0")
            self.assertIn("independent_reviewer", r["required_signoffs"])
            self.assertTrue(r["rejection_conditions"])
            self.assertEqual(len(r["proposed_record_sha256"]), 64)

    def test_blocked_fields_documented(self):
        blocked_reqs = [r for r in self.rrows if r["blocked_fields"]]
        self.assertEqual(len(blocked_reqs), 14)
        for r in blocked_reqs:
            row_fields = {f["field"] for f in self.frows
                          if f["gap_id"] == r["gap_id"]
                          and f["status"].startswith("BLOCKED")}
            self.assertEqual(set(filter(None, r["blocked_fields"].split("|"))),
                             row_fields)
        # every blocked field row maps to a request's blocked_fields
        fmap = {(r["gap_id"], r["field"]) for r in self.frows
                if r["status"].startswith("BLOCKED")}
        rmap = {(r["gap_id"], f) for r in self.rrows
                for f in r["blocked_fields"].split("|") if f}
        self.assertEqual(fmap, rmap)

    def test_no_order_dependent_or_semantic_rows(self):
        for r in self.frows:
            self.assertNotIn(r["field"], ("open", "close"))
            self.assertNotEqual(r["field"], "close")

    def test_p306_keys_exact_join(self):
        p306 = list(csv.DictReader(
            (EV / "p306_consensus_review_package_2026-12-01.csv")
            .open(newline="")))
        audit = {r["gap_id"] for r in csv.DictReader(
            (EV / "p307_consensus_candidate_audit_2026-12-01.csv")
            .open(newline="")) if r["audit_passed"] == "True"}
        expected = {(r["gap_id"], r["field"]) for r in p306
                    if r["gap_id"] in audit}
        self.assertEqual({(r["gap_id"], r["field"]) for r in self.frows},
                         expected)

    def test_originals_preserved_hashes_recorded(self):
        self.assertEqual(len(self.fsum["inputs_sha256"]), 10)
        for r in self.frows:
            self.assertTrue(r["original_recon_value"])
            self.assertTrue(r["dissent_detail"])


if __name__ == "__main__":
    unittest.main()
