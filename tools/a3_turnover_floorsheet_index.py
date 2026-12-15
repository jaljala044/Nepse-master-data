#!/usr/bin/env python3
"""A3 P0 turnover certification — independent floorsheet corroboration index.

Builds per-(symbol, trade_date) turnover sums from INDEPENDENT
transaction-level floorsheet sources, for join against the canonical
turnover sidecar and the SOURCE_TURNOVER_MISSING population.

Sources (each emitted as a separate lineage — never blended):
  kaggle : data/staging/nepse_historical_floorsheet/YYYY/YYYY_MM_DD_floorsheet.csv
           columns: Symbol, Amount
  hf     : data/staging/hf_floorsheet/YYYY-MM-DD.csv.gz
           columns: stock_symbol, amount
  chukul : data/staging/chukul_floorsheet/bydate/YYYY-MM-DD.json
           fields: symbol, amount

Only dates that carry at least one needed key are read. Turnover is
summed with Decimal — no float, no rounding, no zero-fill. A symbol
absent from a floorsheet file contributes nothing (MISSING, not 0).

Output: JSONL rows {"symbol","trade_date","source","turnover","rows"}
where turnover is the exact Decimal string sum of Amount over all
transaction rows for that (symbol, date) in that source.

Research-only: admitted_records=0. This index is corroboration
evidence for Agent-8 adjudication; it does not admit or promote
any record.
"""
import argparse
import csv
import gzip
import json
import sys
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path


def _dec(v):
    try:
        d = Decimal(str(v).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None
    return d if d.is_finite() else None


def iter_kaggle(path: Path):
    with open(path, newline="", encoding="utf-8-sig",
              errors="replace") as f:
        for r in csv.DictReader(f):
            sym = str(r.get("Symbol") or "").strip().upper()
            if not sym:
                continue
            yield sym, _dec(r.get("Amount")), r.get("Amount")


def iter_hf(path: Path):
    with gzip.open(path, "rt", newline="", encoding="utf-8-sig",
                   errors="replace") as f:
        for r in csv.DictReader(f):
            sym = str(r.get("stock_symbol") or "").strip().upper()
            if not sym:
                continue
            yield sym, _dec(r.get("amount")), r.get("amount")


def iter_chukul(path: Path):
    try:
        doc = json.loads(path.read_text(), parse_float=Decimal)
    except Exception:
        return
    if not isinstance(doc, list):
        return
    for it in doc:
        if not isinstance(it, dict):
            continue
        sym = str(it.get("symbol") or "").strip().upper()
        if not sym:
            continue
        yield sym, _dec(it.get("amount")), it.get("amount")


SOURCES = {
    "kaggle": ("nepse_historical_floorsheet", "{y}/{y}_{m:02d}_{d:02d}_floorsheet.csv",
               iter_kaggle),
    "hf": ("hf_floorsheet", "{iso}.csv.gz", iter_hf),
    "chukul": ("chukul_floorsheet/bydate", "{iso}.json", iter_chukul),
}


def needed_keys(sidecar: Path, ledger: Path):
    """Return (needed_dates->symbols, sidecar_map, missing_set,
    corroborated_set handled by caller)."""
    sidecar_map = {}
    dates_symbols = defaultdict(set)
    with open(sidecar, newline="") as f:
        for r in csv.DictReader(f):
            k = (r["symbol"].strip().upper(), r["trade_date"].strip())
            sidecar_map[(r["symbol"], r["security_id"],
                         r["trade_date"])] = r["turnover"]
            dates_symbols[r["trade_date"]].add(k[0])
    missing = set()
    with open(ledger, newline="") as f:
        for r in csv.DictReader(f):
            if r.get("turnover_evidence") == "SOURCE_TURNOVER_MISSING":
                d = r["trade_date"].strip()
                missing.add((r["symbol"].strip().upper(),
                             r["security_id"].strip(), d))
                dates_symbols[d].add(r["symbol"].strip().upper())
    return dates_symbols, sidecar_map, missing


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--staging", required=True)
    ap.add_argument("--sidecar", required=True)
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--source", required=True,
                    choices=sorted(SOURCES))
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    staging = Path(args.staging)
    dates_symbols, _, _ = needed_keys(Path(args.sidecar),
                                    Path(args.ledger))
    subdir, pattern, iterator = SOURCES[args.source]
    root = staging / subdir

    out = open(args.out, "w", encoding="utf-8")
    written = files_seen = files_hit = rows_seen = withheld_total = 0
    for iso in sorted(dates_symbols):
        y, m, d = (int(p) for p in iso.split("-"))
        rel = pattern.format(y=y, m=m, d=d, iso=iso)
        path = root / rel if "{" not in pattern else root / rel
        # kaggle pattern embeds the year dir already
        if args.source == "kaggle":
            path = root / rel
        elif args.source == "hf":
            path = root / rel
        else:
            path = root / rel
        if not path.is_file():
            continue
        files_seen += 1
        wanted = dates_symbols[iso]
        sums = defaultdict(lambda: [Decimal(0), 0])
        tainted = {}
        try:
            for sym, amt, raw in iterator(path):
                rows_seen += 1
                if sym not in wanted:
                    continue
                if amt is None:
                    tainted.setdefault(sym, raw)
                    continue
                slot = sums[sym]
                slot[0] += amt
                slot[1] += 1
        except Exception as exc:
            print(f"WARN unreadable {path}: {exc}", file=sys.stderr)
            continue
        files_hit += 1
        withheld = 0
        for sym, (total, n) in sums.items():
            if sym in tainted:
                withheld += 1
                continue
            out.write(json.dumps({
                "symbol": sym, "trade_date": iso,
                "source": args.source,
                "turnover": format(total.normalize(), "f"),
                "rows": n}) + "\n")
            written += 1
        if tainted:
            samples = "; ".join(
                f"{s}={v!r}" for s, v in list(tainted.items())[:5])
            print(f"WARN invalid transaction amounts in {path}: "
                  f"{len(tainted)} symbol(s) affected, "
                  f"{withheld} aggregate(s) suppressed; "
                  f"samples: {samples}", file=sys.stderr)
        withheld_total += withheld
    out.close()
    print(json.dumps({
        "source": args.source, "needed_dates": len(dates_symbols),
        "files_seen": files_seen, "files_with_rows": files_hit,
        "floorsheet_rows_seen": rows_seen,
        "index_rows_written": written,
        "index_rows_withheld_invalid_amount": withheld_total}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
