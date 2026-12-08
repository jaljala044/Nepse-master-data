"""P306-A: evidence-level consolidation, not canonical admission."""
import argparse
import csv
import hashlib
import io
import json
from collections import Counter
from datetime import date
from pathlib import Path

# Commit and Git blob pins are verified against the exact parsed bytes.
SOURCES = {
    "ohlcv": ("c64422617ff1af52d64d97b914277ac35aeb754d", "evidence/p306_field_level_eligibility_2026-12-01.csv", "56d7849b31f7ad07abc5ee763f3dd9aec9ccbb0e", "trade_date", "eligibility", "OHLCV"),
    "calendar": ("e9938f9a7d8de1edc79fcadd891466ac9aedc7a3", "evidence/p275_ambiguous_calendar_reconciliation_2026-12-01.csv", "0f66b611e27d672e89fc7b610c8a011d5929cc34", "date", "reconciliation", "CALENDAR"),
    "lifecycle": ("e9938f9a7d8de1edc79fcadd891466ac9aedc7a3", "evidence/p275_lifecycle_floorsheet_adjudication_2026-12-01.csv", "771d26ad363235ab99ec16a068cd89e3fac6467b", "queue_earliest_observed", "proposed_disposition", "LIFECYCLE"),
    "ca": ("e9938f9a7d8de1edc79fcadd891466ac9aedc7a3", "evidence/p275_ca_official_news_reconciliation_2026-12-01.csv", "3c1b2597c641bbb6da647272e026edd3a53aa7a7", "event_date", "verdict", "CORPORATE_ACTION"),
    "contracts": ("171efb4609f56be7b083e78d94905adf0cab5885", "evidence/p270_contract_exception_revalidation_2026-12-01.csv", "e13e9049a755a495919ffd62edaf4694abdfec20", "trade_date", "proposed_status", "FLOORSHEET"),
    "gaps": ("8c0f1a504a2846a2c0395c71122e2e4c548fec36", "evidence/p266_gap_inventory_2015_2016_2026-12-01.csv", "c4ed2ac4ebbc275b62446cd311798b816d192d7f", "trade_date", "status", "HISTORICAL_GAP"),
    "adjudication": ("48061409078b19ec642aa162250af9f4c168f463", "evidence/p301_ohlcv_conflict_adjudication_2026-12-01.csv", "f5c54e3410a342dbaf6e354031a0875bda2f1ca5", "trade_date", "p269_disposition", "OHLCV"),
}
FIELDS = ("evidence_id", "source", "source_row", "original_id", "symbol",
          "security_id", "date", "date_role", "period", "category", "field",
          "source_disposition", "review_status", "severity", "owner",
          "blocking_reason", "lineage", "source_commit", "source_path",
          "source_sha256", "source_blob", "source_row_json", "admission_authorized")
REPO = "jaljala044/Nepse-master-data"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def blob(data):
    h = hashlib.sha1()
    h.update(f"blob {len(data)}".encode() + bytes([0]))
    h.update(data)
    return h.hexdigest()


def parse(data):
    with io.TextIOWrapper(io.BytesIO(data), encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError("invalid CSV header")
        rows = list(reader)
    if any(None in row or None in row.values() for row in rows):
        raise ValueError("malformed CSV row")
    return rows


def period(value):
    if not value:
        return "UNKNOWN_DATE"
    try:
        d = date.fromisoformat(value)
        if d.isoformat() != value:
            raise ValueError()
    except ValueError:
        return "UNKNOWN_DATE"
    if d.year < 2015:
        return "PRE_2015_REFERENCE_ONLY"
    return "2015_2016" if d.year <= 2016 else "2017_PLUS"


def normalize(name, rows, sha, commit, path, git_blob, date_column, status_column, category):
    for ordinal, row in enumerate(rows, 1):
        if date_column not in row or status_column not in row:
            raise ValueError(f"missing required source column: {name}")
        if row.get("admitted_records", "0") != "0":
            raise ValueError(f"unexpected admission: {name}:{ordinal}")
        original = json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        dt = row[date_column]
        scope = period(dt)
        status = row[status_column]
        review = "REVIEW_REQUIRED"
        if scope == "PRE_2015_REFERENCE_ONLY":
            review = "EXCLUDED_FROM_RELEASE"
        elif name == "calendar" and status == "RESOLVED_IN_MASTER_DATA":
            review = "SOURCE_RESOLVED_REVIEW_ONLY"
        elif name == "lifecycle" and status == "CONSISTENT":
            review = "SOURCE_RESOLVED_REVIEW_ONLY"
        reason = (row.get("reason_missing_or_disputed") or row.get("restrictions")
                  or row.get("review_note") or row.get("exception_type")
                  or row.get("field_verdicts") or status or "MISSING_SOURCE_DISPOSITION")
        yield dict(zip(FIELDS, (
            digest(f"{name}:{sha}:{ordinal}".encode()), name, ordinal,
            row.get("gap_id", ""), row.get("symbol", ""), row.get("security_id", ""),
            dt, date_column, scope, row.get("category") or category, row.get("field", ""),
            status, review, "P0" if review == "REVIEW_REQUIRED" else "REVIEW",
            row.get("owner") or "UNASSIGNED_REQUIRES_COORDINATION", reason,
            row.get("source_lineage") or row.get("source") or row.get("chronology_basis") or "",
            commit, path, sha, git_blob, original, "false"
        )))


def build(root):
    records, provenance = [], {}
    for name, (commit, path, expected, dc, sc, category) in sorted(SOURCES.items()):
        data = (root / name / path).read_bytes()
        if blob(data) != expected:
            raise ValueError(f"source blob mismatch: {name}")
        sha = digest(data)
        rows = parse(data)
        records.extend(normalize(name, rows, sha, commit, path, expected, dc, sc, category))
        provenance[name] = {"repo": REPO, "commit": commit, "path": path,
                            "git_blob_sha1": expected, "sha256": sha, "rows": len(rows)}
    # Source observations are not unique market records. Cross-producer evidence
    # is retained; no symbol/date fuzzy joins or inferred security identities.
    if len({r["evidence_id"] for r in records}) != len(records):
        raise ValueError("duplicate evidence IDs")
    summary = {"schema": "nepse.p306a.evidence-register/1", "coverage": "PARTIAL",
               "scope": "source observations, not unique market records",
               "source_observations": len(records), "sources": provenance,
               "counts_by_period": dict(Counter(r["period"] for r in records)),
               "counts_by_category": dict(Counter(r["category"] for r in records)),
               "counts_by_review_status": dict(Counter(r["review_status"] for r in records)),
               "counts_by_severity": dict(Counter(r["severity"] for r in records)),
               "pending_sources": ["PR106 canonical diagnostic and turnover cohorts",
                                   "P269/P268 missing-date recovery dispositions",
                                   "P307/P309 successor correction decisions",
                                   "effective-dated security identity and calendar crosswalk"],
               "admitted_records": 0, "production_activation": False, "ai_buy": "DISABLED"}
    return records, summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--inputs", required=True, type=Path)
    p.add_argument("--output-dir", required=True, type=Path)
    args = p.parse_args()
    # Require a new directory outside the source tree; no replacement of evidence.
    root, out = args.inputs.resolve(), args.output_dir.resolve()
    if out == root or root in out.parents or out in root.parents:
        raise ValueError("output directory must be separate from inputs")
    records, summary = build(root)
    out.mkdir(parents=True, exist_ok=False)
    with (out / "register.csv").open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)
    summary["register_sha256"] = digest((out / "register.csv").read_bytes())
    (out / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
