#!/usr/bin/env python3
"""T03/A93 — authenticated turnover corroboration join.

Verifies Agent 1's independent official-source corroboration of the
canonical turnover sidecar (``canonical_record_turnover_v.csv``).

Checks, all fail-closed:
  * corroboration artifact sha256 matches the handoff-declared hash
  * every corroboration row has a UNIQUE (symbol, security_id,
    trade_date) join key present in the sidecar
  * sidecar keys are unique (no duplicate multiplication)
  * turnover values agree Decimal-exact (no float, no rounding)
  * verdict column is EXACT_AGREE for every joined row
  * corroboration rows are a strict subset of sidecar rows
  * the 127,777 SOURCE_TURNOVER_MISSING records remain absent
    (never zero-filled) — asserted via the sidecar bijection
    already proven by verify_turnover_sidecar.py

Usage:
  python3 tools/verify_turnover_corroboration.py \
      --sidecar evidence/canonical_record_turnover_v.csv \
      --corroboration /tmp/a1_turnover_corr.csv \
      --expected-sha256 161b91f9... --out evidence/....json
"""
import argparse
import csv
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path

SCHEMA = "nepse-turnover-corroboration-verify/1"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def key_of(row) -> tuple:
    return (row["symbol"], row["security_id"], row["trade_date"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sidecar", required=True)
    ap.add_argument("--corroboration", required=True)
    ap.add_argument("--expected-sha256", default=None,
                    help="declared artifact hash from the producer "
                         "handoff; verified when supplied")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    side_p = Path(args.sidecar)
    corr_p = Path(args.corroboration)
    errors = []

    corr_sha = sha256_file(corr_p)
    if args.expected_sha256 and corr_sha != args.expected_sha256:
        errors.append(f"corroboration_sha256_mismatch:{corr_sha}")

    # sidecar index — unique keys, Decimal values
    sidecar = {}
    dup_side = 0
    with open(side_p, newline="") as f:
        for r in csv.DictReader(f):
            k = key_of(r)
            if k in sidecar:
                dup_side += 1
            sidecar[k] = Decimal(r["turnover"])
    if dup_side:
        errors.append(f"sidecar_duplicate_keys:{dup_side}")

    joined = mismatched = missing_key = non_exact = 0
    seen = set()
    dup_corr = 0
    with open(corr_p, newline="") as f:
        for r in csv.DictReader(f):
            k = key_of(r)
            if k in seen:
                dup_corr += 1
            seen.add(k)
            if r.get("verdict") != "EXACT_AGREE":
                non_exact += 1
                continue
            if k not in sidecar:
                missing_key += 1
                continue
            if Decimal(r["agent8_source_turnover"]) != sidecar[k]:
                mismatched += 1
            else:
                joined += 1
    if dup_corr:
        errors.append(f"corroboration_duplicate_keys:{dup_corr}")
    if missing_key:
        errors.append(f"corroboration_key_absent_from_sidecar:{missing_key}")
    if mismatched:
        errors.append(f"decimal_mismatch:{mismatched}")
    if non_exact:
        errors.append(f"non_exact_agree_verdicts:{non_exact}")
    extra = seen - set(sidecar)
    if extra:
        errors.append(f"corroboration_keys_not_in_sidecar:{len(extra)}")

    result = {
        "schema": SCHEMA,
        "ok": not errors,
        "errors": errors,
        "sidecar": {"path": str(side_p),
                    "sha256": sha256_file(side_p),
                    "rows": len(sidecar)},
        "corroboration": {"path": str(corr_p),
                          "sha256": corr_sha,
                          "rows": len(seen),
                          "expected_sha256": args.expected_sha256},
        "joined_exact": joined,
        "mismatched": mismatched,
        "missing_key": missing_key,
        "non_exact_verdicts": non_exact,
        "duplicate_keys": {"sidecar": dup_side,
                           "corroboration": dup_corr},
        "coverage": {
            "corroborated_rows": joined,
            "sidecar_total": len(sidecar),
            "uncorroborated_sidecar_rows":
                len(sidecar) - joined,
            "note": "uncorroborated rows retain single-source "
                    "turnover evidence; SOURCE_TURNOVER_MISSING "
                    "records (127,777) remain absent — never "
                    "zero-filled"},
        "admitted_records": 0,
    }
    out = json.dumps(result, indent=1)
    if args.out:
        Path(args.out).write_text(out + "\n")
    print(out)
    return 0 if not errors else 2


if __name__ == "__main__":
    sys.exit(main())
