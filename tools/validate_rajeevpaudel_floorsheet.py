#!/usr/bin/env python3
"""Validate rajeevpaudel/nepse-history pinned floorsheet archive.

Fetches original bytes from raw.githubusercontent.com at the pinned revision,
records SHA-256, parses each daily floorsheet CSV and emits file-level and
contract-level validation rows. Resumable: skips files already present in the
output CSV. Raw bytes are cached under data/staging (gitignored); hashes and
URLs are the durable evidence.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "nepse_historical_validation" / "archive_inventory_validated.csv"
SAMPLES = ROOT / "nepse_historical_validation" / "raw_evidence" / "archive-samples.json"
OUT_DIR = ROOT / "nepse_historical_validation"
FILE_OUT = OUT_DIR / "floorsheet_file_validation.csv"
CONTRACT_OUT = OUT_DIR / "floorsheet_contract_validation.csv"
RAW_DIR = ROOT / "data" / "staging" / "rajeevpaudel_floorsheet_raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

REV = "adc277640ae5d6840eea59b3a134e4dd6b502d56"
BASE = f"https://raw.githubusercontent.com/rajeevpaudel/nepse-history/{REV}"
EXPECTED_HEADER = ["date", "transaction_no", "symbol", "buyer", "seller", "quantity", "rate", "amount"]
WORKERS = 8
RETRIES = 3

FILE_FIELDS = [
    "date", "archive_path", "archive_revision", "url", "retrieved_utc", "sha256",
    "bytes", "http_status", "header_ok", "row_count", "valid_transaction_count",
    "traded_quantity", "turnover_npr", "unique_contract_ids", "duplicate_contract_rows",
    "conflicting_contract_ids", "wrong_session_contracts", "invalid_quantity_rows",
    "invalid_price_rows", "invalid_amount_rows", "missing_broker_rows",
    "proves_trading_activity", "complete_session_coverage", "sample_sha256_match",
    "validation_status", "notes",
]
CONTRACT_FIELDS = [
    "date", "archive_path", "transaction_no", "symbol", "issue_type", "detail",
]


def fetch(url: str, dest: Path) -> tuple[bytes, int]:
    if dest.exists() and dest.stat().st_size > 0:
        return dest.read_bytes(), 200
    last = None
    for attempt in range(RETRIES):
        if dest.exists():
            dest.unlink()
        try:
            res = subprocess.run(
                ["curl", "-L", "--max-time", "60", "-sS", "-o", str(dest), "-w", "%{http_code}", url],
                capture_output=True, text=True, timeout=90,
            )
            status = int((res.stdout or "0").strip() or "0")
            if status == 200 and dest.exists() and dest.stat().st_size > 0:
                return dest.read_bytes(), 200
            if dest.exists():
                dest.unlink()
            if status == 404:
                return b"", 404
            last = RuntimeError(f"curl status={status} stderr={res.stderr[:200]}")
        except Exception as e:  # noqa: BLE001
            last = e
            if dest.exists():
                dest.unlink()
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"fetch failed {url}: {last}")


def fnum(x: str):
    try:
        return float(str(x).replace(",", "").strip())
    except Exception:
        return None


def validate_one(row: dict, samples: dict) -> tuple[dict, list[dict]]:
    date = row["date"]
    path = row["archive_path"]
    url = f"{BASE}/{path}"
    dest = RAW_DIR / path
    dest.parent.mkdir(parents=True, exist_ok=True)
    out = {k: "" for k in FILE_FIELDS}
    out.update({
        "date": date, "archive_path": path, "archive_revision": REV, "url": url,
        "retrieved_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "complete_session_coverage": "UNKNOWN", "validation_status": "FETCH_FAILED",
    })
    issues: list[dict] = []
    try:
        data, status = fetch(url, dest)
    except Exception as e:  # noqa: BLE001
        out["notes"] = str(e)[:500]
        return out, issues
    out["http_status"] = status
    out["bytes"] = len(data)
    if status != 200 or not data:
        out["validation_status"] = "FETCH_FAILED"
        out["notes"] = f"http_status={status}"
        return out, issues
    sha = hashlib.sha256(data).hexdigest()
    out["sha256"] = sha
    smp = samples.get(date)
    out["sample_sha256_match"] = "" if not smp else ("MATCH" if smp.get("sha256") == sha else "MISMATCH")

    text = data.decode("utf-8-sig", errors="replace")
    try:
        reader = csv.reader(io.StringIO(text))
        header = next(reader)
        header_ok = [h.strip().lower() for h in header] == EXPECTED_HEADER
        out["header_ok"] = "TRUE" if header_ok else "FALSE"
        rows = list(reader)
    except Exception as e:  # noqa: BLE001
        out["validation_status"] = "PARSE_FAILED"
        out["notes"] = str(e)[:500]
        return out, issues

    out["row_count"] = len(rows)
    id_map: dict[str, list[dict]] = {}
    exact_dupes = 0
    seen_rows: set[tuple] = set()
    valid = 0
    qty_sum = 0.0
    turnover = 0.0
    wrong_session = 0
    bad_qty = bad_price = bad_amount = missing_broker = 0
    symbols = set()

    for r in rows:
        if len(r) < 8:
            issues.append({"date": date, "archive_path": path, "transaction_no": "", "symbol": "", "issue_type": "MALFORMED_ROW", "detail": f"cols={len(r)}"})
            continue
        d, txn, sym, buyer, seller, qty_s, rate_s, amt_s = [x.strip() for x in r[:8]]
        tup = tuple(r[:8])
        if tup in seen_rows:
            exact_dupes += 1
            issues.append({"date": date, "archive_path": path, "transaction_no": txn, "symbol": sym, "issue_type": "EXACT_DUPLICATE_ROW", "detail": ""})
        seen_rows.add(tup)
        if d != date:
            wrong_session += 1
            issues.append({"date": date, "archive_path": path, "transaction_no": txn, "symbol": sym, "issue_type": "WRONG_SESSION_CONTRACT", "detail": f"row_date={d}"})
        qty, rate, amt = fnum(qty_s), fnum(rate_s), fnum(amt_s)
        row_ok = True
        if not txn or not txn.isdigit():
            issues.append({"date": date, "archive_path": path, "transaction_no": txn, "symbol": sym, "issue_type": "INVALID_CONTRACT_ID", "detail": "non-numeric/empty"})
            row_ok = False
        if qty is None or qty <= 0:
            bad_qty += 1
            issues.append({"date": date, "archive_path": path, "transaction_no": txn, "symbol": sym, "issue_type": "INVALID_QUANTITY", "detail": qty_s})
            row_ok = False
        if rate is None or rate <= 0:
            bad_price += 1
            issues.append({"date": date, "archive_path": path, "transaction_no": txn, "symbol": sym, "issue_type": "INVALID_PRICE", "detail": rate_s})
            row_ok = False
        if amt is None:
            bad_amount += 1
            issues.append({"date": date, "archive_path": path, "transaction_no": txn, "symbol": sym, "issue_type": "INVALID_AMOUNT", "detail": amt_s})
            row_ok = False
        elif qty is not None and rate is not None and abs(amt - qty * rate) > max(1.0, abs(qty * rate) * 0.001):
            bad_amount += 1
            issues.append({"date": date, "archive_path": path, "transaction_no": txn, "symbol": sym, "issue_type": "AMOUNT_MISMATCH", "detail": f"amount={amt_s} qty*rate={qty*rate}"})
            row_ok = False
        if not buyer or not seller:
            missing_broker += 1
            issues.append({"date": date, "archive_path": path, "transaction_no": txn, "symbol": sym, "issue_type": "MISSING_BROKER_ID", "detail": f"buyer={buyer} seller={seller}"})
            row_ok = False
        if row_ok and d == date:
            valid += 1
            qty_sum += qty or 0.0
            turnover += amt or 0.0
            symbols.add(sym)
        if txn:
            id_map.setdefault(txn, []).append((sym, buyer, seller, qty_s, rate_s, amt_s, d))

    conflicts = 0
    for txn, vals in id_map.items():
        uniq = {v[:6] for v in vals}
        if len(vals) > 1 and len(uniq) > 1:
            conflicts += 1
            issues.append({"date": date, "archive_path": path, "transaction_no": txn, "symbol": vals[0][0], "issue_type": "CONFLICTING_CONTRACT_ID", "detail": f"n={len(vals)}"})

    out.update({
        "row_count": len(rows), "valid_transaction_count": valid,
        "traded_quantity": round(qty_sum, 2), "turnover_npr": round(turnover, 2),
        "unique_contract_ids": len(id_map), "duplicate_contract_rows": exact_dupes,
        "conflicting_contract_ids": conflicts, "wrong_session_contracts": wrong_session,
        "invalid_quantity_rows": bad_qty, "invalid_price_rows": bad_price,
        "invalid_amount_rows": bad_amount, "missing_broker_rows": missing_broker,
        "proves_trading_activity": "TRUE" if valid > 0 else "FALSE",
        "sample_sha256_match": out["sample_sha256_match"] or "",
        "validation_status": "VALIDATED" if header_ok else "HEADER_MISMATCH",
        "notes": f"symbols={len(symbols)}",
    })
    if not header_ok:
        out["validation_status"] = "HEADER_MISMATCH"
    return out, issues


def main() -> int:
    inventory = list(csv.DictReader(open(INVENTORY, newline="")))
    targets = [r for r in inventory if r.get("archive_path")]
    samples = json.loads(SAMPLES.read_text()) if SAMPLES.exists() else {}
    done = set()
    if FILE_OUT.exists():
        with open(FILE_OUT, newline="") as f:
            for r in csv.DictReader(f):
                done.add((r["date"], r["archive_path"]))
    targets = [r for r in targets if (r["date"], r["archive_path"]) not in done]
    print(f"targets={len(targets)} already_done={len(done)}", flush=True)
    file_new = not FILE_OUT.exists()
    contract_new = not CONTRACT_OUT.exists()
    ff = open(FILE_OUT, "a", newline="")
    cf = open(CONTRACT_OUT, "a", newline="")
    fw = csv.DictWriter(ff, fieldnames=FILE_FIELDS)
    cw = csv.DictWriter(cf, fieldnames=CONTRACT_FIELDS)
    if file_new:
        fw.writeheader()
    if contract_new:
        cw.writeheader()
    ff.flush(); cf.flush()

    completed = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(validate_one, r, samples): r for r in targets}
        for fut in as_completed(futs):
            row = futs[fut]
            try:
                out, issues = fut.result()
            except Exception as e:  # noqa: BLE001
                out = {k: "" for k in FILE_FIELDS}
                out.update({"date": row["date"], "archive_path": row["archive_path"], "archive_revision": REV,
                            "validation_status": "ERROR", "notes": str(e)[:500]})
                issues = []
            fw.writerow(out)
            for i in issues:
                cw.writerow(i)
            completed += 1
            if completed % 50 == 0:
                ff.flush(); cf.flush()
                print(f"progress {completed}/{len(targets)} last={out.get('date')}", flush=True)
    ff.close(); cf.close()
    print("DONE", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
