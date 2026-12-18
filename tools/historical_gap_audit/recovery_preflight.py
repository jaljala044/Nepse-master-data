#!/usr/bin/env python3
"""Read-only local recovery preflight. No admission or inferred certification."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

INPUTS = (
    "turnover_reconciliation_20261208/master_turnover_recovery_register.csv",
    "turnover_reconciliation_20261208/consolidated_multi_evidence_104031.csv",
    "turnover_reconciliation_20261208/consolidated_multi_evidence_manifest.json",
    "turnover_reconciliation_20261208/P02_stage5_merolagani_reconciliation_1966.csv",
    "turnover_reconciliation_20261208/P02_stage6_merolagani_reconciliation_1966.csv",
    "offline_reconciliation/20261210_011158/additional_unique_turnover_candidates.csv",
    "offline_reconciliation/20261210_011158/remaining_turnover_930.csv",
    "offline_reconciliation/20261210_011158/mathematical_872_validation.csv",
    "offline_reconciliation/20261210_011158/floorsheet_49_validation.csv",
    "offline_reconciliation/20261210_011158/source_hash_verification_v2.csv",
    "owner_finalization_9_20261211_165120/master_turnover_recovery_register_updated.csv",
    "owner_finalization_9_20261211_165120/final_9_owner_corrections.csv",
    "controller/evidence_manifest_v2.json",
)

def inspect(root):
    root = root.resolve(strict=True)
    reports = []
    for relative in INPUTS:
        result = {"relative_path": relative}
        try:
            path = (root / relative).resolve(strict=True)
            if not path.is_relative_to(root) or not path.is_file():
                raise ValueError("not a regular file within recovery root")
            data = path.read_bytes()
            result.update(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
            if Path(relative).suffix == ".csv":
                reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
                header = next(reader, [])
                if not header or any(not h.strip() for h in header) or len(set(header)) != len(header):
                    raise ValueError("invalid CSV header")
                count = 0
                for row in reader:
                    if len(row) != len(header):
                        raise ValueError("CSV row width mismatch")
                    count += 1
                result.update(columns=header, rows=count)
            else:
                obj = json.loads(data)
                if not isinstance(obj, (dict, list)):
                    raise ValueError("invalid JSON root")
                result.update(json_type=type(obj).__name__)
            result["status"] = "PARSED_HASHED"
        except (OSError, ValueError, csv.Error) as exc:
            result.update(status="BLOCKED_INPUT", error_type=type(exc).__name__)
        reports.append(result)
    return {"methodology":"recovery-preflight-v1", "files":reports,
            "complete":all(r["status"] == "PARSED_HASHED" for r in reports),
            "certification_performed":False, "admitted_records":0}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    result = inspect(p.parse_args().root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["complete"] else 2

if __name__ == "__main__":
    raise SystemExit(main())
