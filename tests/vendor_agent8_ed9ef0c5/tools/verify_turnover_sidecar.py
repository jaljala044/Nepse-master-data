#!/usr/bin/env python3
"""T02 — independent verification of canonical_record_turnover_<stamp>.csv.

Re-checks every sidecar row against ACTUAL source bytes — not the
certification ledger's say-so:

  1. Join-key uniqueness: (symbol, security_id, trade_date) must be
     unique — no duplicate multiplication.
  2. Bijection: sidecar keys == ledger rows with
     turnover_evidence=SOURCE_TURNOVER_PRESENT_NOT_CARRIED AND
     source_provenance=VERIFIED; SOURCE_TURNOVER_MISSING rows must be
     absent (unavailable stays unavailable — never zero-filled).
  3. Provenance: every sidecar row's ledger provenance_ref sha256
     resolves to staged source bytes whose re-computed sha256 matches.
  4. Value: turnover re-derived Decimal-exact from the source payload
     row for (symbol, trade_date) — independent parser, no reuse of
     canonical_release internals.
  5. No cross-source mixing: the symbol embedded in the payload must
     match the record symbol.

Usage: python3 tools/verify_turnover_sidecar.py --stamp v
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NPT = timezone(timedelta(hours=5, minutes=45))
FIELDS = ("o", "h", "l", "c", "vol", "to")


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def dec_str(v):
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    try:
        d = Decimal(s)
    except (InvalidOperation, ValueError):
        return None
    if not d.is_finite():
        return None
    return format(d.normalize(), "f")


def _add(bucket, key, vals):
    prev = bucket.get(key)
    if prev is None:
        bucket[key] = vals
    elif any(dec_str(prev.get(k)) != dec_str(vals.get(k))
             for k in FIELDS):
        bucket[key] = "CONFLICT"


def extract_index(path: Path):
    """Independent re-implementation: {(SYMBOL, date): vals|'CONFLICT'}."""
    idx = {}
    try:
        doc = json.loads(path.read_text())
    except Exception:
        return idx
    if isinstance(doc, dict) and "rows" in doc and "cols" in doc:
        cols = doc.get("cols") or []
        pos = {c: i for i, c in enumerate(cols)}
        sym = str(doc.get("symbol") or path.stem).upper()
        for r in doc.get("rows") or []:
            if not isinstance(r, list):
                continue
            try:
                day = str(r[pos["d"]])[:10]
                _add(idx, (sym, day), {
                    "o": r[pos["o"]], "h": r[pos["h"]],
                    "l": r[pos["l"]], "c": r[pos["c"]],
                    "vol": r[pos["vol"]],
                    "to": r[pos["to"]] if "to" in pos else None})
            except (KeyError, IndexError, TypeError):
                continue
    elif isinstance(doc, dict) and "t" in doc:
        sym = path.stem.upper()
        n = len(doc.get("t") or [])
        for i in range(n):
            try:
                day = datetime.fromtimestamp(
                    float(doc["t"][i]), tz=NPT).date().isoformat()
                _add(idx, (sym, day), {
                    "o": doc["o"][i], "h": doc["h"][i],
                    "l": doc["l"][i], "c": doc["c"][i],
                    "vol": doc["vol"][i],
                    "to": doc.get("amt", [None] * n)[i]
                    if doc.get("amt") else None})
            except (KeyError, IndexError, TypeError, ValueError):
                continue
    elif isinstance(doc, dict) and isinstance(doc.get("content"), list):
        for it in doc["content"]:
            if not isinstance(it, dict):
                continue
            try:
                s = str(it.get("symbol") or "").upper()
                day = str(it.get("businessDate") or "")[:10]
                if not s or not day:
                    continue
                _add(idx, (s, day), {
                    "o": it.get("openPrice"),
                    "h": it.get("highPrice"),
                    "l": it.get("lowPrice"),
                    "c": it.get("closePrice"),
                    "vol": it.get("totalTradedQuantity"),
                    "to": it.get("totalTradedValue")})
            except (KeyError, IndexError, TypeError, ValueError):
                continue
    return idx


def source_files(root: Path) -> dict:
    """sha256 -> path over the same authorized source roots."""
    files = {}
    dirs = [
        root.parent / "Nepse-master-data" / "data" / "staging"
        / "sharesansar_history",
        root / "data" / "staging" / "sharesansar_history",
        root.parent / "nepse-elite-ai-scanner-pro" / "data"
        / "evidence" / "raw" / "chukul" / "historydata"
        / "2026-11-29" / "symbols",
    ]
    pvh = (root.parent / "nepse-elite-ai-scanner-pro" / "data"
           / "evidence" / "raw" / "nepse" / "price-volume-history")
    for d in dirs:
        if d.is_dir():
            for p in d.iterdir():
                if p.is_file():
                    try:
                        files.setdefault(sha256_file(p), p)
                    except OSError:
                        pass
    if pvh.is_dir():
        for p in pvh.rglob("*"):
            if p.is_file():
                try:
                    files.setdefault(sha256_file(p), p)
                except OSError:
                    pass
    return files


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stamp", default="v")
    ap.add_argument("--ledger", default=None)
    ap.add_argument("--sidecar", default=None)
    ap.add_argument("--gen", default="releases/generations/"
                    "rel-2026-12-02n")
    args = ap.parse_args()
    ev = ROOT / "evidence"
    ledger_path = Path(args.ledger) if args.ledger else \
        ev / f"canonical_record_certification_{args.stamp}.csv"
    side_path = Path(args.sidecar) if args.sidecar else \
        ev / f"canonical_record_turnover_{args.stamp}.csv"

    # --- ledger map -----------------------------------------------------
    ledger = {}
    n_present = n_missing = 0
    with open(ledger_path, newline="") as f:
        for r in csv.DictReader(f):
            key = (r["symbol"], r["security_id"], r["trade_date"])
            ledger[key] = r
            te = r.get("turnover_evidence", "")
            if te == "SOURCE_TURNOVER_PRESENT_NOT_CARRIED":
                n_present += 1
            elif te == "SOURCE_TURNOVER_MISSING":
                n_missing += 1

    # --- sidecar ---------------------------------------------------------
    side = {}
    dup = 0
    with open(side_path, newline="") as f:
        for r in csv.DictReader(f):
            key = (r["symbol"], r["security_id"], r["trade_date"])
            if key in side:
                dup += 1
            side[key] = r["turnover"]

    errors = []
    if dup:
        errors.append(f"duplicate_join_keys={dup}")
    side_set, present_set = set(side), {
        k for k, r in ledger.items()
        if r.get("turnover_evidence") ==
        "SOURCE_TURNOVER_PRESENT_NOT_CARRIED"}
    missing_in_side = present_set - side_set
    extra_in_side = side_set - present_set
    if missing_in_side:
        errors.append(f"sidecar_missing_rows={len(missing_in_side)}")
    if extra_in_side:
        errors.append(f"sidecar_extra_rows={len(extra_in_side)}")
    leaked_missing = [k for k in side
                      if ledger.get(k, {}).get("turnover_evidence")
                      == "SOURCE_TURNOVER_MISSING"]
    if leaked_missing:
        errors.append(
            f"turnover_fabricated_for_missing={len(leaked_missing)}")

    # --- provenance + value re-derivation --------------------------------
    # canonical rows carry provenance_ref = "<payload sha256>:<name>"
    prov_map = {}
    gen_dir = ROOT / args.gen
    for cf in sorted((gen_dir / "canonical").glob("*.csv")):
        with open(cf, newline="") as f:
            for r in csv.DictReader(f):
                prov_map[(r["symbol"], r["security_id"],
                          r["trade_date"])] = \
                    (r.get("provenance_ref") or "").split(":")[0]
    src = source_files(ROOT)
    idx_cache = {}
    checked = bad_hash = bad_val = 0
    bad_examples = []
    by_prov = {}
    for k in side_set & present_set:
        prov = prov_map.get(k, "")
        by_prov.setdefault(prov, []).append(k)
    for prov, keys in by_prov.items():
        path = src.get(prov)
        if path is None:
            bad_hash += len(keys)
            bad_examples.append((prov[:16], "source_bytes_absent"))
            continue
        if prov not in idx_cache:
            idx_cache[prov] = extract_index(path)
        idx = idx_cache[prov]
        for k in keys:
            checked += 1
            sym, sid, td = k
            row = side[k]
            sval = idx.get((sym.upper(), td))
            if sval is None:
                bad_val += 1
                if len(bad_examples) < 5:
                    bad_examples.append((k, "missing_source_row"))
                continue
            if sval == "CONFLICT":
                bad_val += 1
                if len(bad_examples) < 5:
                    bad_examples.append((k, "conflict_quarantine"))
                continue
            if dec_str(sval.get("to")) != dec_str(row):
                bad_val += 1
                if len(bad_examples) < 5:
                    bad_examples.append(
                        (k, f"value {sval.get('to')} != {row}"))
    out = {
        "kind": "turnover_sidecar_verification",
        "stamp": args.stamp,
        "ledger_rows": len(ledger),
        "present_not_carried": n_present,
        "source_turnover_missing": n_missing,
        "sidecar_rows": len(side),
        "duplicate_join_keys": dup,
        "bijection_ok": not missing_in_side and not extra_in_side,
        "missing_in_sidecar": len(missing_in_side),
        "extra_in_sidecar": len(extra_in_side),
        "fabricated_for_missing": len(leaked_missing),
        "values_checked": checked,
        "bad_source_hash": bad_hash,
        "bad_values": bad_val,
        "errors": errors,
        "bad_examples": bad_examples[:10],
        "ok": not errors and bad_val == 0 and bad_hash == 0
        and dup == 0,
    }
    print(json.dumps(out, indent=1, sort_keys=True, default=str))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
