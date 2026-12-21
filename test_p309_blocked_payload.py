import copy
import hashlib
import tempfile
from pathlib import Path
from unittest.mock import patch
from tools import p309_consensus_correction_staging as staging
import unittest
from tools.p309_consensus_correction_staging import (sha256_obj, validate_blocked_payload,
    validate_output_bindings, PINNED, SOURCE_PINS)
import json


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
        self.request["required_signoffs"] = "independent_reviewer+release_gate_owner"
        self.request["rejection_conditions"] = "reject if independent evidence fails"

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


    def test_output_binding_mutations(self):
        p = self.payload
        source = dict(gap_id=p["gap_id"], symbol=p["symbol"], trade_date=p["trade_date"],
                      field="volume", original_recon_value="10", proposed_consensus_value="11",
                      verdict="test", detail="test", field_semantics="test",
                      chronology_status="test", adjustment_basis="raw")
        field = dict(source, security_id="1", status="BLOCKED_INSUFFICIENT_EVIDENCE",
                     admitted_records=0, dissent_detail=source["detail"])
        del field["detail"]
        request = dict(self.request, status="BLOCKED_SOURCE_VERIFICATION", approved_by="",
                       admitted_records=0, proposed_record=p, proposed_record_sha256=sha256_obj(p),
                       required_signoffs="independent_reviewer+release_gate_owner",
                       rejection_conditions="reject if evidence conflicts")
        for key, source_path in (
            ("p306_package_sha256", staging.P306_CSV),
            ("p307_audit_sha256", staging.P307_AUDIT),
            ("p272_ledger_sha256", staging.P272_CSV),
            ("p301_ledger_sha256", staging.P301_CSV),
            ("p286_audit_sha256", staging.P286_AUDIT),
            ("p248_ca_sha256", staging.P248_CA),
        ):
            request[key] = SOURCE_PINS[source_path.name]
        summary = dict(admitted_records=0, production_activation=False,
                       pinned_commits=PINNED, inputs_sha256=SOURCE_PINS,
                       counts=dict(proposed=0, blocked=1,
                                   fields_verified_from_pinned_sources=0,
                                   request_payloads_reproducible=1,
                                   source_lineages_independently_established=0,
                                   approved=0, admitted=0, requests_pending=0,
                                   requests_blocked=1, requests_approved=0,
                                   requests_admitted=0,
                                   by_status={"BLOCKED_INSUFFICIENT_EVIDENCE": 1}))
        fd = dict(summary=summary, rows=[field])
        rd = dict(summary=summary, requests=[request])
        def csv_row(r):
            return {k: json.dumps(v, sort_keys=True) if k == "proposed_record" else str(v)
                    for k, v in r.items()}
        def check(f, r, fj, rj):
            return validate_output_bindings(f, r, fj, rj, [source],
                                            [{"gap_id": "G1", "security_id": "1"}], {"G1"})
        fc, rc = [csv_row(field)], [csv_row(request)]
        self.assertEqual(check(fc, rc, fd, rd), [])
        for key, value in (("required_signoffs", ""), ("required_signoffs", "owner"),
                           ("rejection_conditions", "")):
            altered = copy.deepcopy(rd)
            altered["requests"][0][key] = value
            self.assertTrue(check(fc, [csv_row(altered["requests"][0])], fd, altered))
        altered = copy.deepcopy(rd)
        altered["requests"][0]["proposed_record"]["fields"]["volume"]["status"] = "BLOCKED_IDENTITY"
        payload = altered["requests"][0]["proposed_record"]
        altered["requests"][0]["proposed_record_sha256"] = sha256_obj(payload)
        self.assertTrue(check(fc, [csv_row(altered["requests"][0])], fd, altered))
        false_claims = {
            "fields_verified_from_pinned_sources": 16,
            "source_lineages_independently_established": 14,
            "approved": 14, "admitted": 14, "blocked": 0,
            "requests_blocked": 0,
        }
        for key, false_value in false_claims.items():
            fj, rj = copy.deepcopy(fd), copy.deepcopy(rd)
            fj["summary"]["counts"][key] = false_value
            rj["summary"]["counts"][key] = false_value
            self.assertIn("summary count mismatch", check(fc, rc, fj, rj))
        for key in (k for k in request if k.endswith("_sha256") and k != "proposed_record_sha256"):
            altered = copy.deepcopy(rd)
            altered["requests"][0][key] = "0" * 64
            self.assertIn("request source digest mismatch " + key,
                          check(fc, [csv_row(altered["requests"][0])], fd, altered))
        for key, value in (("approved_by", "self"), ("admitted_records", 1)):
            altered = copy.deepcopy(rd)
            altered["requests"][0][key] = value
            self.assertTrue(check(fc, rc, fd, altered))
        altered = copy.deepcopy(rd)
        altered["requests"][0]["symbol"] = "WRONG"
        altered["requests"][0]["proposed_record"]["symbol"] = "WRONG"
        altered["requests"][0]["proposed_record_sha256"] = sha256_obj(altered["requests"][0]["proposed_record"])
        self.assertTrue(check(fc, [csv_row(altered["requests"][0])], fd, altered))
        for key, value in (("original_recon_value", "999"), ("status", "PROPOSED_PENDING_REVIEW")):
            altered = copy.deepcopy(fd)
            altered["rows"][0][key] = value
            self.assertTrue(check([csv_row(altered["rows"][0])], rc, altered, rd))
        self.assertTrue(check(fc, rc, dict(summary=summary, rows=[]), rd))


class SourceIntegrityTests(unittest.TestCase):
    def test_real_versioned_bundle_and_source_sha256(self):
        digests = {}
        for name in sorted(staging.SOURCE_BLOB_PINS):
            path = staging.ROOT / name
            raw = path.read_bytes()
            blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
            self.assertEqual(blob, staging.SOURCE_BLOB_PINS[name])
            digests[name] = hashlib.sha256(raw).hexdigest()
        print("P309_UNDERLYING_SHA256=" + json.dumps(digests, sort_keys=True))
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "versioned"
            summary = staging.run(target)
            self.assertEqual(summary["counts"]["blocked"], 16)
            self.assertEqual(summary["coverage"]["admission_requests"], 14)
            self.assertEqual(summary["admitted_records"], 0)
            self.assertEqual(staging.validate(target), 0)
            # Export the validated, generated text via hosted CI logs for
            # publication as a new immutable repository evidence directory.
            import base64
            for file in sorted(target.iterdir()):
                raw = file.read_bytes()
                print("P309_EXPORT=" + json.dumps({
                    "name": file.name, "sha256": hashlib.sha256(raw).hexdigest(),
                    "base64": base64.b64encode(raw).decode("ascii"),
                }, separators=(",", ":")))

    def test_review_ledger_snapshot_survives_replacement(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            csv_path = root / "ledger.csv"
            json_path = root / "ledger.json"
            original_csv = b"gap_id,security_id\nG1,123\n"
            original_json = b'{"readiness": "NOT_READY"}'
            csv_path.write_bytes(original_csv)
            json_path.write_bytes(original_json)
            pins = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in (csv_path, json_path)}
            with patch.object(staging, "EV", root), patch.object(staging, "SOURCE_PINS", pins):
                snapshots = staging.verify_input_pins()
                csv_path.write_bytes(b"gap_id,security_id\nG1,999\n")
                json_path.write_bytes(b'{"readiness": "READY"}')
                self.assertEqual(staging.ledger_csv(snapshots, csv_path),
                                 [{"gap_id": "G1", "security_id": "123"}])
                self.assertEqual(staging.ledger_json(snapshots, json_path),
                                 {"readiness": "NOT_READY"})
                with self.assertRaisesRegex(ValueError, "source digest mismatch"):
                    staging.verify_input_pins()

    def test_published_bundle_and_no_ledger_reopen(self):
        target = staging.EV / "p309_run_2026-12-17_ci50114361497"
        expected = {
            "p309_admission_requests_2026-12-15.csv": "54ad11d661c6cfa27f180a72d98ccd51de7bd4bb626069c6ab6bfa395e6fc425",
            "p309_admission_requests_2026-12-15.json": "336736b859d0e427a284aa953126f914c2faf40d34009e960b18023166c2177a",
            "p309_field_corrections_2026-12-15.csv": "099a6763c4ecedb3cc4ed50a3926a206495ab3fd4b3f9f3d799559ea264bf860",
            "p309_field_corrections_2026-12-15.json": "b300fa1105c2d9a8a32d789cd20719bb7748209f5028f4fa3fa2d329ca48d001",
        }
        self.assertEqual({p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in target.iterdir()}, expected)
        snapshots = staging.verify_input_pins()
        original_open = Path.open
        def guard(path, *args, **kwargs):
            if path.parent == staging.EV and path.name in staging.SOURCE_PINS:
                raise AssertionError("reopened verified ledger: " + path.name)
            return original_open(path, *args, **kwargs)
        # Simulate ledger paths becoming unavailable immediately after
        # verification. Both operations must consume only the snapshot.
        with patch.object(staging, "verify_input_pins", return_value=snapshots):
            with patch.object(Path, "open", guard):
                self.assertEqual(staging.validate(target), 0)
                with tempfile.TemporaryDirectory() as td:
                    generated = Path(td) / "fresh"
                    summary = staging.run(generated)
                    self.assertEqual(summary["inputs_sha256"], SOURCE_PINS)
                    self.assertEqual(summary["counts"]["blocked"], 16)
                    self.assertEqual(summary["coverage"]["admission_requests"], 14)
                    self.assertEqual(staging.validate(generated), 0)

    def test_pinned_source_snapshot_rejects_modification(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "source.csv"
            raw = b"symbol,volume\nTEST,10\n"
            source.write_bytes(raw)
            blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
            with (
                patch.object(staging, "ROOT", root),
                patch.object(staging, "SOURCE_BLOB_PINS", {"source.csv": blob}),
                patch.object(staging, "UNDERLYING_SHA256_PINS",
                             {"source.csv": hashlib.sha256(raw).hexdigest()}),
            ):
                self.assertEqual(staging.pinned_source_rows(source), [{"symbol": "TEST", "volume": "10"}])
                source.write_bytes(raw.replace(b"10", b"99"))
                with self.assertRaisesRegex(ValueError, "blob mismatch"):
                    staging.pinned_source_rows(source)

    def test_duplicate_control_and_reconstruction_rows(self):
        rows = [{"symbol": "TEST", "trade_date": "2015-01-01", "volume": "10"},
                {"symbol": "TEST", "trade_date": "2015-01-01", "volume": "11"}]
        with patch.object(staging, "pinned_source_rows", return_value=rows):
            with self.assertRaisesRegex(ValueError, "duplicate control source row"):
                staging.control_rows_for({("TEST", "2015-01-01")})
            with self.assertRaisesRegex(ValueError, "duplicate reconstruction source row"):
                staging.recon_row_for("TEST", "2015-01-01")

    def test_existing_evidence_directory_is_immutable(self):
        with tempfile.TemporaryDirectory() as td:
            target = Path(td)
            evidence = target / staging.OUT_REQ_JSON.name
            evidence.write_bytes(b"original evidence")
            with self.assertRaises(FileExistsError):
                staging.run(target)
            self.assertEqual(evidence.read_bytes(), b"original evidence")
            with self.assertRaisesRegex(ValueError, "new versioned output directory"):
                staging.run()


if __name__ == "__main__":
    unittest.main()
