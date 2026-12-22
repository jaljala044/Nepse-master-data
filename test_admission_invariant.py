"""CI invariant: admitted_records must remain 0 absent a verified release gate.

Scans every committed evidence artifact for nonzero admission claims. The
release-gate machinery (tools/release_gate.py) is separately tested in
test_release_gate.py; this test guards the artifact-level invariant so no
evidence file can silently claim admitted records.
"""
import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence"


def _walk_json(node, path="$"):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "admitted_records" and isinstance(value, int) and value != 0:
                yield path, value
            yield from _walk_json(value, f"{path}.{key}")
    elif isinstance(node, list):
        for i, item in enumerate(node):
            yield from _walk_json(item, f"{path}[{i}]")


class AdmissionInvariantTests(unittest.TestCase):
    def test_no_evidence_artifact_claims_nonzero_admitted_records(self):
        violations = []
        for path in sorted(EVIDENCE.rglob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for loc, value in _walk_json(data):
                violations.append(f"{path.relative_to(ROOT)}:{loc}={value}")
        self.assertEqual(violations, [], "nonzero admitted_records found: " + "; ".join(violations[:10]))

    def test_no_csv_admitted_records_column_is_nonzero(self):
        violations = []
        for path in sorted(EVIDENCE.rglob("*.csv")):
            try:
                with path.open(newline="", encoding="utf-8-sig") as fh:
                    for row in csv.DictReader(fh):
                        raw = (row.get("admitted_records") or "").strip()
                        if raw and raw not in {"0", "0.0"}:
                            violations.append(f"{path.relative_to(ROOT)}:{row.get('symbol') or row.get('key') or '?'}={raw}")
            except (OSError, csv.Error):
                continue
        self.assertEqual(violations, [], "nonzero admitted_records in CSV: " + "; ".join(violations[:10]))

    def test_release_gate_still_fail_closed_on_current_state(self):
        """The committed gate state must not admit records without a verified approval."""
        from tools import release_gate
        # Evaluate against a copy-free read: apply_gate only writes output on
        # success; current request/approval mismatch must yield admitted=0.
        result = release_gate.apply_gate(ROOT, "2026-11-29")
        self.assertEqual(result.get("admitted"), 0)


if __name__ == "__main__":
    unittest.main()
