"""Qualify P309 as the replacement path without rewriting legacy P308 evidence."""
import copy
import csv
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from tools import p309_consensus_correction_staging as admission
from tools import p308_consensus_correction_staging as legacy

EV = Path(__file__).resolve().parent / "evidence"
BUNDLE = EV / "p309_run_2026-12-17_ci50114361497"
# Exact SHA-256 of P308 baseline f4c441c6779df82a368c222ac36fe6ccda211d22.
LEGACY_SHA256 = {
    "p308_admission_requests_2026-12-01.csv": "ba0b686f5bbe173fee1a1b623ac6ab052f476c3f96aedb00c968bf5b64999128",
    "p308_admission_requests_2026-12-01.json": "b5d245225ff1df2e9dca2c81d4b79930c4008967c212e8123cff8c9a74531145",
    "p308_field_corrections_2026-12-01.csv": "ec5dc221ec4721ce45d7c43e5a04d4717dcd490062a41d4988b6ba1cf6718bc0",
    "p308_field_corrections_2026-12-01.json": "184a1015d61dcaa1220f83614660a960e2636b4a8e6f3c1d9590e5a490b720e8",
}


class P309LegacyCoverageTests(unittest.TestCase):
    def test_original_p308_artifacts_are_preserved(self):
        for name, digest in LEGACY_SHA256.items():
            with self.subTest(name=name):
                self.assertEqual(hashlib.sha256((EV / name).read_bytes()).hexdigest(), digest)

    def test_legacy_entrypoints_refuse_without_writing_evidence(self):
        before = {name: hashlib.sha256((EV / name).read_bytes()).hexdigest()
                  for name in LEGACY_SHA256}
        with self.assertRaisesRegex(RuntimeError, "P308 staging/validation is retired"):
            legacy.run()
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(legacy.validate(), 1)
        self.assertIn("P308 staging/validation is retired", out.getvalue())
        for command in ("run", "validate"):
            with self.subTest(command=command):
                result = subprocess.run(
                    [sys.executable, str(EV.parent / "tools" /
                     "p308_consensus_correction_staging.py"), command],
                    capture_output=True, text=True, check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("P308 staging/validation is retired", result.stderr)
        self.assertEqual({name: hashlib.sha256((EV / name).read_bytes()).hexdigest()
                          for name in LEGACY_SHA256}, before)
        self.assertEqual(before, LEGACY_SHA256)

    def test_control_row_value_disagreement_blocks_at_field_level(self):
        row = {"field": "volume", "detail": "recon=620|control=560|srijan=620",
               "proposed_consensus_value": "620", "original_recon_value": "620"}
        audit = {"audit_passed": "True",
                 "field_detail": json.dumps([{"field": "volume", "recon": "620",
                                              "control": "560", "srijan": "620"}])}
        status, checks = admission.verify_field(
            row, audit, {"price_basis": "raw", "volume": "999"}, {"symbol": "X"})
        self.assertFalse(checks["control_value_matches"])
        self.assertEqual(status, "BLOCKED_INSUFFICIENT_EVIDENCE")

    def test_validate_rejects_synchronized_rehashed_legacy_payload_errors(self):
        source = json.loads((BUNDLE / admission.OUT_REQ_JSON.name).read_text())
        for case in ("non_object", "fallback"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as temp:
                out = Path(temp) / "bundle"
                shutil.copytree(BUNDLE, out)
                doc = copy.deepcopy(source)
                req = doc["requests"][0]
                if case == "non_object":
                    req["proposed_record"] = []
                    expected = "invalid payload object"
                else:
                    # This is an unstaged control-only field, not a reviewed correction.
                    req["proposed_record"]["fields"]["close"]["proposed_value"] = "99"
                    expected = "actionable value in blocked payload"
                req["proposed_record_sha256"] = admission.sha256_obj(req["proposed_record"])
                (out / admission.OUT_REQ_JSON.name).write_text(json.dumps(doc))
                rows = []
                for request in doc["requests"]:
                    rows.append({**request, "proposed_record": json.dumps(
                        request["proposed_record"], sort_keys=True)})
                with (out / admission.OUT_REQ_CSV.name).open("w", newline="") as f:
                    writer = csv.DictWriter(f, fieldnames=list(rows[0]))
                    writer.writeheader()
                    writer.writerows(rows)
                stdout = io.StringIO()
                with redirect_stdout(stdout):
                    self.assertEqual(admission.validate(out), 1)
                self.assertIn(expected, stdout.getvalue())
                self.assertNotIn("JSON/CSV row mismatch", stdout.getvalue())
                self.assertNotIn("payload hash mismatch", stdout.getvalue())

    def test_p309_requests_keep_required_review_metadata(self):
        requests = json.loads((BUNDLE / admission.OUT_REQ_JSON.name).read_text())["requests"]
        self.assertEqual(len(requests), 14)
        for req in requests:
            self.assertEqual(req["required_signoffs"], "independent_reviewer+release_gate_owner")
            self.assertTrue(req["rejection_conditions"])
            self.assertEqual(req["status"], "BLOCKED_SOURCE_VERIFICATION")
            self.assertEqual(req["approved_by"], "")
            self.assertEqual(req["admitted_records"], 0)


    def _rewrite_request_outputs(self, out, document):
        (out / admission.OUT_REQ_JSON.name).write_text(
            json.dumps(document, sort_keys=True), encoding="utf-8")
        rows = []
        for request in document["requests"]:
            rows.append({
                key: (json.dumps(value, sort_keys=True)
                      if key == "proposed_record"
                      else "" if value is None else str(value))
                for key, value in request.items()
            })
        with (out / admission.OUT_REQ_CSV.name).open(
                "w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)

    def test_fresh_output_rejects_missing_review_metadata_even_when_csv_json_match(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "bundle"
            shutil.copytree(BUNDLE, out)
            document = json.loads(
                (out / admission.OUT_REQ_JSON.name).read_text(encoding="utf-8"))
            document["requests"][0]["required_signoffs"] = ""
            document["requests"][0]["rejection_conditions"] = ""
            self._rewrite_request_outputs(out, document)
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                self.assertEqual(admission.validate(out), 1)
            self.assertIn("invalid required signoffs", stdout.getvalue())
            self.assertIn("missing rejection conditions", stdout.getvalue())
            self.assertNotIn("JSON/CSV row mismatch", stdout.getvalue())

    def test_fresh_output_rejects_payload_status_conflict_with_correction_row(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "bundle"
            shutil.copytree(BUNDLE, out)
            document = json.loads(
                (out / admission.OUT_REQ_JSON.name).read_text(encoding="utf-8"))
            request = document["requests"][0]
            payload = request["proposed_record"]
            field = next(iter(payload["fields"]))
            original_status = payload["fields"][field]["status"]
            alternatives = [status for status in admission.FIELD_STATUSES
                            if status.startswith("BLOCKED")
                            and status != original_status]
            self.assertTrue(alternatives)
            payload["fields"][field]["status"] = alternatives[0]
            request["proposed_record_sha256"] = admission.sha256_obj(payload)
            self._rewrite_request_outputs(out, document)
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                self.assertEqual(admission.validate(out), 1)
            self.assertIn("request payload status mismatch", stdout.getvalue())
            self.assertNotIn("JSON/CSV row mismatch", stdout.getvalue())

if __name__ == "__main__":
    unittest.main()
