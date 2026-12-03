#!/usr/bin/env python3
"""P131/P2 row-level contract exception ledger over the kaggle floorsheet tape.

Emits per-row exceptions that the first-trade sweep only counts in aggregate:

- AMOUNT_ARITHMETIC_MISMATCH — |amount - qty*rate| > 0.01 NPR (P2-03)
- CONTRACT_ID_DATE_PREFIX_MISMATCH — normalized contract-ID YYYYMMDD prefix
  != file trade date (P2-04)
- CONTRACT_ID_DUPLICATE — same normalized contract ID appearing more than
  once within a session (within one file or across same-date files) (P2-05)
- BROKER_CODE_SYNTAX_FAIL — buyer/seller not an integer broker code 1..999
- ROW_DATE_MISMATCH — row date field != file trade date
- MALFORMED_NUMERIC — qty/rate/amount not parseable as finite Decimals
- NONPOSITIVE_OR_INVALID — qty <= 0 or non-integral, or rate <= 0

Scope: every data row in every staged floorsheet file (all symbols, not only
the 281 eligible equities). Derived evidence only: admitted_records=0.
"""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import io
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SWEEP_TOOL = ROOT / "tools/p131_lifecycle_first_trade_sweep.py"
OUT = ROOT / "evidence/p131_contract_exception_ledger_2026-11-30"
STAMP = "2026-11-30"

_spec = importlib.util.spec_from_file_location("p131_sweep", SWEEP_TOOL)
p131 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(p131)

NEPSE_DATA = p131.NEPSE_DATA
FILE_HASH_MANIFEST = OUT / "floorsheet_file_hash_manifest.csv"
EXCEPTION_ROWS = OUT / "exception_rows.csv"
SUMMARY = OUT / "summary.json"

ROW_FIELDS = [
    "trade_date", "file_path", "file_sha256", "row_number", "symbol",
    "contract_id", "exception", "qty", "rate", "amount",
    "expected_amount", "amount_diff", "buyer", "seller", "row_date",
]


def normalize_contract_id(cid: str) -> str:
    cid = str(cid).strip()
    cid = re.sub(r"\.0+$", "", cid.split(".")[0] if "." in cid else cid)
    return cid


def prefix_date(cid: str):
    m = p131.CONTRACT_DATE_RE.match(cid)
    return "-".join(m.groups()) if m else ""


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    files = sorted(
        (p for p in NEPSE_DATA.rglob("*.csv") if p.is_file()),
        key=lambda p: (p131.file_date(p) or "9999-99-99", str(p)),
    )
    exc_rows = []
    file_manifest = []
    totals = Counter()
    per_date_ids = defaultdict(Counter)  # trade_date -> contract_id -> count
    per_date_files = defaultdict(set)
    skipped_files = Counter()

    for path in files:
        fdate = p131.file_date(path)
        rel = path.relative_to(ROOT).as_posix()
        if not fdate:
            skipped_files["invalid_trade_date"] += 1
            continue
        try:
            raw = path.read_bytes()
            text = raw.decode("utf-8-sig")
        except (OSError, UnicodeDecodeError):
            skipped_files["unreadable_or_undecodable"] += 1
            continue
        digest = hashlib.sha256(raw).hexdigest()
        rdr = csv.reader(io.StringIO(text))
        try:
            header = next(rdr)
        except StopIteration:
            header = []
        schema_ok = [h.strip().lower() for h in header[:9]] == p131.EXPECTED_HEADER
        if not schema_ok:
            skipped_files["schema_mismatch"] += 1
        data_rows = 0
        for i, row in enumerate(rdr, start=2):  # line 1 = header
            if len(row) < 9:
                totals["short_rows"] += 1
                continue
            data_rows += 1
            sym = row[2].strip()
            cid_raw = row[1].strip()
            cid = normalize_contract_id(cid_raw)
            qty, rate, amount = p131.dec(row[5]), p131.dec(row[6]), p131.dec(row[7])
            row_date = row[8].strip()[:10]
            buyer, seller = row[3].strip(), row[4].strip()

            exceptions = []
            malformed = qty is None or rate is None or amount is None
            if malformed:
                exceptions.append("MALFORMED_NUMERIC")
            qty_int = qty is not None and qty == qty.to_integral_value() and qty > 0
            rate_ok = rate is not None and rate.is_finite() and rate > 0
            amt_ok = (
                not malformed
                and amount.is_finite()
                and abs(amount - qty * rate) <= p131.AMOUNT_TOLERANCE
            )
            if not malformed and not amt_ok:
                exceptions.append("AMOUNT_ARITHMETIC_MISMATCH")
            if not (qty_int and rate_ok):
                exceptions.append("NONPOSITIVE_OR_INVALID")
            pdate = prefix_date(cid)
            if not pdate:
                exceptions.append("CONTRACT_ID_UNPARSEABLE")
            elif pdate != fdate:
                exceptions.append("CONTRACT_ID_DATE_PREFIX_MISMATCH")
            if not (p131.broker_code_syntax_ok(buyer) and p131.broker_code_syntax_ok(seller)):
                exceptions.append("BROKER_CODE_SYNTAX_FAIL")
            if row_date and row_date != fdate:
                exceptions.append("ROW_DATE_MISMATCH")

            if cid:
                per_date_ids[fdate][cid] += 1
            per_date_files[fdate].add(rel)

            for ex in exceptions:
                totals[ex] += 1
                expected = (qty * rate) if (qty is not None and rate is not None) else None
                diff = (amount - expected) if (amount is not None and expected is not None) else None
                exc_rows.append({
                    "trade_date": fdate, "file_path": rel, "file_sha256": digest,
                    "row_number": i, "symbol": sym, "contract_id": cid_raw,
                    "exception": ex, "qty": row[5], "rate": row[6], "amount": row[7],
                    "expected_amount": str(expected) if expected is not None else "",
                    "amount_diff": str(diff) if diff is not None else "",
                    "buyer": buyer, "seller": seller, "row_date": row_date,
                })
        file_manifest.append({
            "path": rel, "sha256": digest, "trade_date": fdate,
            "data_rows": data_rows, "schema_ok": schema_ok,
        })
        if len(file_manifest) % 400 == 0:
            print(f"scanned {len(file_manifest)} files exceptions={len(exc_rows)}", flush=True)

    # Duplicate contract IDs: emit one ledger row per duplicated (date, id).
    dup_pairs = 0
    dup_extra_rows = 0
    dup_by_date = Counter()
    for fdate, id_counts in per_date_ids.items():
        dups = {cid: n for cid, n in id_counts.items() if n > 1}
        for cid, n in dups.items():
            dup_pairs += 1
            dup_extra_rows += n - 1
            dup_by_date[fdate] += n - 1
            for fpath in sorted(per_date_files[fdate]):
                exc_rows.append({
                    "trade_date": fdate, "file_path": fpath, "file_sha256": "",
                    "row_number": "", "symbol": "", "contract_id": cid,
                    "exception": "CONTRACT_ID_DUPLICATE",
                    "qty": "", "rate": "", "amount": "",
                    "expected_amount": "", "amount_diff": "",
                    "buyer": "", "seller": "", "row_date": "",
                    "detail": f"occurrences={n}",
                })
    totals["CONTRACT_ID_DUPLICATE"] = dup_extra_rows

    with open(FILE_HASH_MANIFEST, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["path", "sha256", "trade_date", "data_rows", "schema_ok"])
        w.writeheader()
        w.writerows(file_manifest)

    fields = ROW_FIELDS + ["detail"]
    with open(EXCEPTION_ROWS, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(exc_rows)

    by_exception = Counter(r["exception"] for r in exc_rows)
    by_exception_date = defaultdict(Counter)
    for r in exc_rows:
        if r["exception"] != "CONTRACT_ID_DUPLICATE":
            by_exception_date[r["exception"]][r["trade_date"][:4]] += 1
    summary = {
        "kind": "p131_contract_exception_ledger",
        "stamp": STAMP,
        "source": "data/staging/kaggle_floorsheet/NEPSE_data",
        "files_scanned": len(file_manifest),
        "files_skipped": dict(skipped_files),
        "data_rows_scanned": sum(m["data_rows"] for m in file_manifest),
        "exception_row_count": len(exc_rows),
        "exception_counts": dict(totals),
        "duplicate_contract_id_pairs": dup_pairs,
        "duplicate_contract_id_extra_occurrences": dup_extra_rows,
        "duplicate_contract_id_top_dates": dup_by_date.most_common(20),
        "exception_counts_by_year": {k: dict(v) for k, v in by_exception_date.items()},
        "admitted_records": 0,
        "note": "Row-level ledger for sweep aggregate exceptions (P2-03 amount arithmetic, P2-04 contract-ID date prefix, P2-05 duplicate IDs) plus broker-syntax, row-date and numeric-malformed checks across ALL symbols in the staged tape. CONTRACT_ID_DUPLICATE rows are emitted once per file containing the duplicated session ID with occurrences count in detail; file_sha256/row_number are blank for these aggregate rows.",
    }
    SUMMARY.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({"files": summary["files_scanned"], "rows": summary["data_rows_scanned"],
                      "exception_rows": len(exc_rows), "counts": dict(totals)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
