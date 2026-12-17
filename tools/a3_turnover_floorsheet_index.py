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
import os
import sys
import tempfile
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
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row_number, r in enumerate(csv.DictReader(f), start=1):
            sym = str(r.get("Symbol") or "").strip().upper()
            raw = r.get("Amount")
            if not sym:
                if str(raw or "").strip():
                    raise ValueError(f"missing_kaggle_symbol:{path}:{row_number}")
                continue
            yield sym, _dec(raw), raw


def iter_hf(path: Path):
    with gzip.open(path, "rt", newline="", encoding="utf-8-sig") as f:
        for row_number, r in enumerate(csv.DictReader(f), start=1):
            sym = str(r.get("stock_symbol") or "").strip().upper()
            raw = r.get("amount")
            if not sym:
                if str(raw or "").strip():
                    raise ValueError(f"missing_hf_symbol:{path}:{row_number}")
                continue
            yield sym, _dec(raw), raw


def iter_chukul(path: Path):
    try:
        doc = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid_chukul_json:{path}") from exc
    if not isinstance(doc, list):
        raise ValueError(f"invalid_chukul_payload_not_list:{path}")
    for row_number, it in enumerate(doc, start=1):
        if not isinstance(it, dict):
            raise ValueError(f"invalid_chukul_row_not_object:{path}:{row_number}")
        sym = str(it.get("symbol") or "").strip().upper()
        if not sym:
            raise ValueError(f"missing_chukul_symbol:{path}:{row_number}")
        yield sym, _dec(it.get("amount")), it.get("amount")


def aggregate_transactions(rows, wanted):
    """Return exact sums and tainted symbols; invalid amounts suppress a symbol."""
    sums = defaultdict(lambda: [Decimal(0), 0])
    tainted = {}
    rows_seen = 0
    for sym, amount, raw in rows:
        rows_seen += 1
        if sym not in wanted:
            continue
        if amount is None:
            tainted.setdefault(sym, raw)
            continue
        sums[sym][0] += amount
        sums[sym][1] += 1
    return sums, tainted, rows_seen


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

    out_path = Path(args.out)
    resolved_out = out_path.resolve()
    protected_inputs = [Path(args.sidecar).resolve(), Path(args.ledger).resolve()]
    if resolved_out in protected_inputs:
        raise ValueError("output_must_not_overwrite_sidecar_or_ledger")
    if resolved_out.is_relative_to(staging.resolve()):
        raise ValueError("output_must_be_outside_read_only_staging")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix="." + out_path.name + ".",
                                    suffix=".tmp", dir=str(out_path.parent))
    out = os.fdopen(fd, "w", encoding="utf-8", newline="")
    written = files_seen = files_hit = rows_seen = withheld_total = 0
    try:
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
              sums, tainted, file_rows_seen = aggregate_transactions(iterator(path), wanted)
              rows_seen += file_rows_seen
          except Exception as exc:
              raise RuntimeError(f"source_file_rejected:{path}:{exc}") from exc
          files_hit += 1
          withheld = 0
          for sym in sorted(set(sums) | set(tainted)):
              if sym in tainted:
                  withheld += 1
                  continue
              total, n = sums[sym]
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
      out.flush()
      os.fsync(out.fileno())
      out.close()
      os.replace(tmp_path, out_path)
    except Exception:
      out.close()
      try:
        os.unlink(tmp_path)
      except FileNotFoundError:
        pass
      raise
    print(json.dumps({
        "source": args.source, "needed_dates": len(dates_symbols),
        "files_seen": files_seen, "files_with_rows": files_hit,
        "floorsheet_rows_seen": rows_seen,
        "index_rows_written": written,
        "index_rows_withheld_invalid_amount": withheld_total}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
