#!/usr/bin/env python3
"""Emit admitted-data caveats: corporate-action suspect events that land
inside the human-approved Tier-A admitted set.

The canonical dataset is RAW/unadjusted. Consumers computing returns across
a flagged event_date must apply a corporate-action adjustment or exclude
the (prev_admitted_date -> event_date) pair.

Inputs (all SHA-pinned in the output manifest):
  evidence/release_admission_<stamp>.json          admitted key triples
  evidence/security_identity_lifecycle_master_<stamp>.csv  symbol->security_id
  evidence/corporate_action_suspect_register_<stamp>.csv  suspect events

Outputs:
  evidence/admitted_data_caveats_<stamp>.json / .csv
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--stamp", default="2026-11-29")
    args = ap.parse_args()
    root = Path(args.root)
    ev = root / "evidence"

    admission_path = ev / f"release_admission_{args.stamp}.json"
    lifecycle_path = ev / f"security_identity_lifecycle_master_{args.stamp}.csv"
    register_path = ev / f"corporate_action_suspect_register_{args.stamp}.csv"
    for p in (admission_path, lifecycle_path, register_path):
        if not p.exists():
            raise SystemExit(f"missing input: {p}")

    admission = json.loads(admission_path.read_text())
    admitted = {(k[0], k[1]) for k in admission["keys"]}

    sym2sid = {}
    with open(lifecycle_path, newline="") as f:
        for r in csv.DictReader(f):
            sym2sid[r["symbol"]] = r["security_id"]

    caveats = []
    unresolved = []
    with open(register_path, newline="") as f:
        for r in csv.DictReader(f):
            if not r["event_tier"].startswith("A_"):
                continue
            sid = sym2sid.get(r["symbol"])
            if sid is None:
                unresolved.append(r["symbol"])
                continue
            if (sid, r["event_date"]) not in admitted:
                unresolved.append(f"{r['symbol']}:{r['event_date']}")
                continue
            # register prev_admitted_date is calendar-prev-day and can be a
            # weekend; the consumer needs the previous admitted session.
            prior = sorted(d for s, d in admitted if s == sid and d < r["event_date"])
            prev_session = prior[-1] if prior else ""
            caveats.append({
                "symbol": r["symbol"],
                "security_id": sid,
                "event_date": r["event_date"],
                "prev_admitted_session": prev_session,
                "register_prev_admitted_date": r["prev_admitted_date"],
                "overnight_return": r["overnight_return"],
                "price_ratio_bucket": r["price_ratio_bucket"],
                "classification": r["classification"],
                "caveat": "UNVERIFIED_CORPORATE_ACTION_CANDIDATE_RAW_BASIS",
            })

    out_json = ev / f"admitted_data_caveats_{args.stamp}.json"
    out_csv = ev / f"admitted_data_caveats_{args.stamp}.csv"
    manifest = {
        "kind": "admitted_data_caveats",
        "stamp": args.stamp,
        "note": ("RAW/unadjusted canonical dataset. Each row marks an "
                 "unverified corporate-action candidate inside the admitted "
                 "set; consumers must adjust or exclude the "
                 "prev_admitted_session -> event_date return pair."),
        "release_admission": str(admission_path.name),
        "release_admission_sha256": sha256_file(admission_path),
        "register": str(register_path.name),
        "register_sha256": sha256_file(register_path),
        "lifecycle_master": str(lifecycle_path.name),
        "lifecycle_master_sha256": sha256_file(lifecycle_path),
        "admitted_tier": admission.get("admitted_tier"),
        "caveat_count": len(caveats),
        "unresolved_register_rows": unresolved,
        "csv": out_csv.name,
        "csv_sha256": None,
        "admitted_records": 0,
    }
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(caveats[0]) if caveats else [
            "symbol", "security_id", "event_date", "prev_admitted_session",
            "register_prev_admitted_date", "overnight_return",
            "price_ratio_bucket", "classification", "caveat"])
        w.writeheader()
        w.writerows(caveats)
    manifest["csv_sha256"] = sha256_file(out_csv)
    out_json.write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"caveats={len(caveats)} unresolved={len(unresolved)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
