"""Cross-bundle qualification: numeric research candidates never become admission values."""
import csv
import json
import unittest
from pathlib import Path

from tools import p309_consensus_correction_staging as admission

EV = Path(__file__).resolve().parent / "evidence"
BUNDLE = EV / "p309_run_2026-12-17_ci50114361497"


class P309IntegrationEvidenceTests(unittest.TestCase):
    def test_distinct_research_candidates_cannot_promote_admission_payloads(self):
        with (EV / "p309_exact_key_candidate_disposition_2026-12-17.csv").open(newline="") as f:
            candidates = list(csv.DictReader(f))
        fields = json.loads((BUNDLE / admission.OUT_FIELD_JSON.name).read_text())
        requests = json.loads((BUNDLE / admission.OUT_REQ_JSON.name).read_text())
        result = json.loads((EV / "p309_targeted_reconciliation_results_2026-12-17.json").read_text())
        def key(row):
            return (row["gap_id"], row["symbol"], row["trade_date"], row["field"])
        self.assertEqual(len(candidates), 16)
        self.assertEqual(len({key(r) for r in candidates}), 16)
        self.assertEqual({key(r) for r in candidates}, {key(r) for r in fields["rows"]})
        by_gap = {r["gap_id"]: r for r in requests["requests"]}
        self.assertEqual(len(by_gap), 14)
        self.assertEqual(set(by_gap), {r["gap_id"] for r in candidates})
        verified = [r for r in candidates if r["status"] == "NUMERICALLY_VERIFIED"]
        self.assertEqual(len(verified), 5)
        for row in candidates:
            self.assertEqual(row["admitted_records"], "0")
            request = by_gap[row["gap_id"]]
            self.assertEqual(request["status"], "BLOCKED_SOURCE_VERIFICATION")
            self.assertEqual(request["approved_by"], "")
            self.assertEqual(request["admitted_records"], 0)
            payload = request["proposed_record"]
            self.assertEqual(admission.validate_blocked_payload(request, payload), [])
            self.assertIsNone(payload["fields"][row["field"]]["proposed_value"])
        for summary in (fields["summary"], requests["summary"], result):
            self.assertEqual(summary["admitted_records"], 0)
            self.assertIs(summary["production_activation"], False)
        self.assertEqual(admission.validate(BUNDLE), 0)


if __name__ == "__main__":
    unittest.main()
