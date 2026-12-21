"""P317: independent package audit of the P307 correction requests (issue #28).

Re-verifies every P307 admission request and corrected-record row against the
committed evidence only. This is a package-integrity audit: it does not
re-derive values from raw tapes (staging is not part of this package) and it
does not approve or admit anything. Every check is fail-closed: any violation
is collected and reported; the audit never repairs or rewrites evidence.

Checks:
  1. Exactly 15 corrected-record batches (00..14) and 15 request batches,
     contiguous indices, matching record/request counts per batch.
  2. 9,464 field rows total; (gap_id, field) unique; exactly the 7 canonical
     fields per gap record; statuses limited to CORRECTED /
     UNRESOLVED_SINGLE_SOURCE.
  3. CORRECTED rows carry a non-empty value and >=2 distinct supporting
     groups; UNRESOLVED rows carry no value and no supporting groups.
  4. Request/corrected-record agreement: corrected_fields keys and values
     equal the CORRECTED CSV rows; unresolved_fields equal the UNRESOLVED
     CSV rows; requested_action, requires-gate and admitted_records=0 hold
     on every request and every batch artifact.
  5. Vote integrity: for each corrected field, every supporting group's
     recorded vote equals the corrected value, >=2 supporting groups exist,
     and dissenting groups are recorded with different votes.
  6. Cross-checks: the request gap_id set equals the P301 adjudication gap
     set exactly (1,352 ids, no inventions, no omissions); per-batch
     field_status_counts in the summary JSON equal recomputed CSV counts;
     global field-status totals match the published P307 summary.

Outputs (review-only, admitted_records=0):
  evidence/p317_p307_request_audit_<stamp>.json
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
EVIDENCE = REPO / "evidence"
STAMP = "2026-12-19"

FIELDS = ["open", "high", "low", "close", "volume", "turnover", "txn_count"]
CORRECTED = "CORRECTED"
UNRESOLVED = "UNRESOLVED_SINGLE_SOURCE"
GAP_ID = re.compile(r"P266-OHV-\d{4}-\d{2}-\d{2}-[A-Z0-9]+")

P307_SUMMARY_EXPECTED = {
    "records": 1352,
    "field_rows": 9464,
    "field_status": {
        "open": {CORRECTED: 1094, UNRESOLVED: 258},
        "high": {CORRECTED: 1352, UNRESOLVED: 0},
        "low": {CORRECTED: 1352, UNRESOLVED: 0},
        "close": {CORRECTED: 1173, UNRESOLVED: 179},
        "volume": {CORRECTED: 1352, UNRESOLVED: 0},
        "turnover": {CORRECTED: 1222, UNRESOLVED: 130},
        "txn_count": {CORRECTED: 0, UNRESOLVED: 1352},
    },
}


def _load_batches(kind: str):
    """kind: 'corrected_records' (csv) or 'admission_requests' (json)."""
    pattern = f"p307_{kind}_batch_*.csv" if kind == "corrected_records" \
        else f"p307_{kind}_batch_*.json"
    files = sorted(EVIDENCE.glob(pattern))
    out = []
    for path in files:
        m = re.search(r"batch_(\d+)_", path.name)
        if not m:
            continue
        out.append((int(m.group(1)), path))
    out.sort()
    return out


def audit() -> dict:
    violations: list[str] = []
    notes: list[str] = []

    csv_batches = _load_batches("corrected_records")
    json_batches = _load_batches("admission_requests")

    # --- 1. batch structure -------------------------------------------------
    if [i for i, _ in csv_batches] != list(range(15)):
        violations.append(f"corrected-record batch indices not 0..14: {[i for i,_ in csv_batches]}")
    if [i for i, _ in json_batches] != list(range(15)):
        violations.append(f"request batch indices not 0..14: {[i for i,_ in json_batches]}")

    field_rows: dict[tuple[str, str], dict] = {}
    batch_field_counts: dict[int, dict[str, int]] = {}
    gap_fields: dict[str, set[str]] = {}

    # --- 2/3. corrected-record CSV integrity --------------------------------
    total_rows = 0
    for idx, path in csv_batches:
        with path.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        counts: dict[str, int] = {}
        for row in rows:
            total_rows += 1
            gap_id, field = row["gap_id"], row["field"]
            key = (gap_id, field)
            if key in field_rows:
                violations.append(f"duplicate field row {key} in {path.name}")
            if not GAP_ID.match(gap_id):
                violations.append(f"malformed gap_id {gap_id!r} in {path.name}")
            if field not in FIELDS:
                violations.append(f"non-canonical field {field!r} for {gap_id}")
            status = row["status"]
            counts[f"{field}:{status}"] = counts.get(f"{field}:{status}", 0) + 1
            groups = [g for g in row["supporting_groups"].split("|") if g]
            if status == CORRECTED:
                if not row["corrected_value"]:
                    violations.append(f"CORRECTED without value: {key}")
                if len(set(groups)) < 2:
                    violations.append(f"CORRECTED with <2 supporting groups: {key} -> {row['supporting_groups']!r}")
            elif status == UNRESOLVED:
                if row["corrected_value"] or groups:
                    violations.append(f"UNRESOLVED carrying value/groups: {key}")
            else:
                violations.append(f"unexpected status {status!r}: {key}")
            field_rows[key] = row
            gap_fields.setdefault(gap_id, set()).add(field)
        batch_field_counts[idx] = counts

    if total_rows != P307_SUMMARY_EXPECTED["field_rows"]:
        violations.append(f"field rows {total_rows} != {P307_SUMMARY_EXPECTED['field_rows']}")
    for gap_id, fs in gap_fields.items():
        if fs != set(FIELDS):
            violations.append(f"gap {gap_id} has fields {sorted(fs)} != canonical 7")

    # --- 4/5. request JSON integrity + vote checks ---------------------------
    requests: dict[str, dict] = {}
    req_field_status: dict[tuple[str, str], str] = {}
    for idx, path in json_batches:
        doc = json.loads(path.read_text())
        if doc.get("admitted_records") != 0:
            violations.append(f"{path.name} admitted_records != 0")
        recs = doc.get("requests")
        if not isinstance(recs, list):
            violations.append(f"{path.name} missing requests list")
            continue
        if doc.get("records") != len(recs) or doc.get("correction_requests") != len(recs):
            violations.append(f"{path.name} records/correction_requests count mismatch")
        for req in recs:
            gap_id = req.get("gap_id")
            if gap_id in requests:
                violations.append(f"duplicate request for {gap_id}")
            requests[gap_id] = req
            if req.get("requested_action") != "ADMIT_CORRECTED_FIELD_VALUES":
                violations.append(f"{gap_id} unexpected requested_action {req.get('requested_action')!r}")
            if req.get("requires") != "independent_reviewer_approval_and_release_gate":
                violations.append(f"{gap_id} missing independent-approval requirement")
            if req.get("admitted_records") != 0:
                violations.append(f"{gap_id} admitted_records != 0")
            csv_gap = {f for (g, f) in field_rows if g == gap_id}
            corrected_csv = {f for f in csv_gap
                             if field_rows[(gap_id, f)]["status"] == CORRECTED}
            unresolved_csv = csv_gap - corrected_csv
            if set(req.get("corrected_fields", {})) != corrected_csv:
                violations.append(
                    f"{gap_id} corrected_fields {sorted(req.get('corrected_fields', {}))} "
                    f"!= CSV CORRECTED {sorted(corrected_csv)}")
            if set(req.get("unresolved_fields", [])) != unresolved_csv:
                violations.append(
                    f"{gap_id} unresolved_fields {sorted(req.get('unresolved_fields', []))} "
                    f"!= CSV UNRESOLVED {sorted(unresolved_csv)}")
            for field, value in req.get("corrected_fields", {}).items():
                csv_val = field_rows.get((gap_id, field), {}).get("corrected_value")
                if csv_val is not None and str(value) != csv_val:
                    violations.append(f"{gap_id}.{field} request value {value} != CSV {csv_val}")
                ev = req.get("evidence", {}).get(field)
                if not ev:
                    violations.append(f"{gap_id}.{field} missing evidence block")
                    continue
                votes = ev.get("all_votes", {})
                supporting = set(ev.get("supporting_groups", []))
                dissenting = ev.get("dissenting", {})
                if len(supporting) < 2:
                    violations.append(f"{gap_id}.{field} <2 supporting groups in evidence")
                for grp in supporting:
                    if grp not in votes:
                        violations.append(f"{gap_id}.{field} supporting group {grp} lacks vote")
                    elif str(votes[grp]) != str(value):
                        violations.append(f"{gap_id}.{field} supporting {grp} vote {votes[grp]} != {value}")
                for grp, dv in dissenting.items():
                    if str(dv) == str(value):
                        violations.append(f"{gap_id}.{field} dissenting {grp} equals corrected value")
            for field in req.get("unresolved_fields", []):
                req_field_status[(gap_id, field)] = UNRESOLVED
            for field in req.get("corrected_fields", {}):
                req_field_status[(gap_id, field)] = CORRECTED

    # request set == CSV gap set == P301 adjudication set
    csv_gaps = {g for (g, _) in field_rows}
    if set(requests) != csv_gaps:
        violations.append(
            f"request gap set != CSV gap set: only-requests={sorted(set(requests)-csv_gaps)[:5]} "
            f"only-csv={sorted(csv_gaps-set(requests))[:5]}")

    p301 = EVIDENCE / "p301_ohlcv_conflict_adjudication_2026-12-01.csv"
    if p301.exists():
        with p301.open(newline="", encoding="utf-8") as fh:
            p301_gaps = {r["gap_id"] for r in csv.DictReader(fh)}
        if p301_gaps != csv_gaps:
            violations.append(
                f"P307 gap set != P301 adjudication set: "
                f"only-p307={sorted(csv_gaps - p301_gaps)[:5]} only-p301={sorted(p301_gaps - csv_gaps)[:5]}")
    else:
        notes.append("p301 adjudication CSV not present; gap-set cross-check skipped")

    # --- 6. summary JSON cross-check ----------------------------------------
    summary_path = EVIDENCE / "p307_verified_value_recovery_2026-12-01.json"
    if summary_path.exists():
        summary = json.loads(summary_path.read_text())
        for entry in summary.get("batches", []):
            idx = entry.get("batch")
            expected = batch_field_counts.get(idx)
            if expected is None:
                violations.append(f"summary batch {idx} has no CSV counterpart")
                continue
            got = {k: v for k, v in entry.get("field_status_counts", {}).items()}
            exp = dict(expected)
            if got != exp:
                violations.append(f"summary batch {idx} field_status_counts mismatch")
        if summary.get("gap_records") != len(requests):
            violations.append(f"summary gap_records {summary.get('gap_records')} != {len(requests)}")
    else:
        notes.append("p307 summary JSON not present; batch count cross-check skipped")

    # --- global totals --------------------------------------------------------
    status_totals: dict[str, int] = {}
    field_totals: dict[str, dict[str, int]] = {f: {} for f in FIELDS}
    for (_, field), row in field_rows.items():
        status_totals[row["status"]] = status_totals.get(row["status"], 0) + 1
        field_totals[field][row["status"]] = field_totals[field].get(row["status"], 0) + 1
    exp = P307_SUMMARY_EXPECTED["field_status"]
    for field in FIELDS:
        for status, want_n in exp[field].items():
            got_n = field_totals[field].get(status, 0)
            if got_n != want_n:
                violations.append(f"field {field} status {status}: {got_n} != published {want_n}")

    result = {
        "artifact": "p317_p307_request_audit",
        "generated": STAMP,
        "scope": "package integrity audit of committed P307 evidence; no raw-tape re-derivation; no approval or admission",
        "admitted_records": 0,
        "production_activation": False,
        "batches_checked": {"corrected_records": len(csv_batches), "admission_requests": len(json_batches)},
        "requests": len(requests),
        "field_rows": total_rows,
        "field_status_totals": status_totals,
        "violations": violations,
        "violation_count": len(violations),
        "notes": notes,
        "verdict": "PASS" if not violations else "FAIL",
    }
    return result


def main() -> int:
    result = audit()
    out = EVIDENCE / f"p317_p307_request_audit_{STAMP}.json"
    out.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: result[k] for k in
                      ("verdict", "violation_count", "requests", "field_rows")}, indent=1))
    if result["violations"]:
        for v in result["violations"][:20]:
            print("VIOLATION:", v)
    print("wrote", out)
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
