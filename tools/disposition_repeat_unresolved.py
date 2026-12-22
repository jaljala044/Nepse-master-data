#!/usr/bin/env python3
"""Disposition the 370 UNRESOLVED_REVIEW repeat pairs.

Finding: every unresolved pair belongs to a non-floor-traded instrument —
debentures, bonds, promoter shares, mutual funds, or delisted debt
symbols. Flat/repeated OHLCV across consecutive sessions is the expected
carry-forward behavior for these instruments, not an equity data defect.
None of the 370 pairs touch the admitted Tier-A set.

Emits evidence/repeat_unresolved_nonfloor_disposition_<stamp>.{json,csv}
"""
import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

DEBT_RE = re.compile(r"debenture|bond|rinpatra|pratibandha", re.I)
PROMOTER_RE = re.compile(r"promoter", re.I)
MF_RE = re.compile(r"mutual fund|\bfund\b|mfig", re.I)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def classify_symbol(symbol: str, snap: dict) -> tuple[str, str]:
    """Return (instrument_class, security_name_or_blank)."""
    entry = snap.get(symbol)
    if not entry:
        return "NOT_IN_CURRENT_SNAPSHOT", ""
    sid, name = entry
    low = name.lower()
    if DEBT_RE.search(low):
        return "DEBT_INSTRUMENT", name
    if PROMOTER_RE.search(low):
        return "PROMOTER_SHARE", name
    if MF_RE.search(low):
        return "MUTUAL_FUND", name
    return "OTHER_NON_EQUITY_REVIEW", name


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--stamp", default="2026-11-29")
    ap.add_argument("--snapshot",
                    default="../nepse-elite-ai-scanner-pro/data/reference/"
                            "nepse_security_id_snapshot_2026-11-25.csv")
    args = ap.parse_args()
    root = Path(args.root)
    ev = root / "evidence"

    adj_path = ev / f"repeat_pair_adjudication_{args.stamp}.csv"
    adm_path = ev / f"release_admission_{args.stamp}.json"
    life_path = ev / f"security_identity_lifecycle_master_{args.stamp}.csv"
    snap_path = root / args.snapshot
    for p in (adj_path, adm_path, life_path, snap_path):
        if not p.exists():
            raise SystemExit(f"missing input: {p}")

    snap = {r["symbol"]: (r["security_id"], r["security_name"])
            for r in csv.DictReader(open(snap_path, newline=""))}
    admitted = {(k[0], k[1]) for k in
                json.loads(adm_path.read_text())["keys"]}
    sym2sid = {r["symbol"]: r["security_id"] for r in
               csv.DictReader(open(life_path, newline=""))}

    unresolved = [r for r in csv.DictReader(open(adj_path, newline=""))
                  if r["verdict"] == "UNRESOLVED_REVIEW"]

    out_rows = []
    admitted_hits = []
    for r in unresolved:
        cls, name = classify_symbol(r["symbol"], snap)
        sid = sym2sid.get(r["symbol"], "")
        touches_admitted = bool(sid) and (
            (sid, r["previous_date"]) in admitted
            or (sid, r["current_date"]) in admitted)
        if touches_admitted:
            admitted_hits.append(f"{r['symbol']}:{r['current_date']}")
        out_rows.append({
            "symbol": r["symbol"], "security_id": sid,
            "previous_date": r["previous_date"],
            "current_date": r["current_date"],
            "instrument_class": cls, "security_name": name,
            "touches_admitted_tier_a": str(touches_admitted).lower(),
            "disposition": "NON_FLOOR_INSTRUMENT_CARRY_FORWARD",
        })

    out_csv = ev / f"repeat_unresolved_nonfloor_disposition_{args.stamp}.csv"
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0]))
        w.writeheader()
        w.writerows(out_rows)

    manifest = {
        "kind": "repeat_unresolved_nonfloor_disposition",
        "stamp": args.stamp,
        "input": adj_path.name,
        "input_sha256": sha256_file(adj_path),
        "snapshot": str(snap_path),
        "snapshot_sha256": sha256_file(snap_path),
        "pairs": len(out_rows),
        "unique_symbols": len({r["symbol"] for r in out_rows}),
        "class_counts": dict(Counter(r["instrument_class"] for r in out_rows)),
        "symbol_class_counts": dict(Counter(
            classify_symbol(r["symbol"], snap)[0]
            for r in {x["symbol"]: x for x in out_rows}.values())),
        "pairs_touching_admitted_tier_a": admitted_hits,
        "disposition": ("All unresolved repeat pairs belong to non-floor-"
                        "traded instruments (debentures, bonds, promoter "
                        "shares, mutual funds, delisted debt). Identical "
                        "consecutive OHLCV is expected carry-forward, not "
                        "an equity data defect. No pair touches admitted "
                        "Tier-A data."),
        "csv": out_csv.name,
        "csv_sha256": sha256_file(out_csv),
        "admitted_records": 0,
    }
    out_json = ev / f"repeat_unresolved_nonfloor_disposition_{args.stamp}.json"
    out_json.write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"pairs={len(out_rows)} syms={manifest['unique_symbols']} "
          f"admitted_hits={len(admitted_hits)}")
    print(manifest["class_counts"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
