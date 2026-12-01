#!/usr/bin/env python3
"""P270 — revalidate devin-owned P266 CONTRACT_ROW_EXCEPTION gaps against raw bytes.

For each of the 378 P266 contract-row exceptions (amount arithmetic, contract-ID
duplicate, broker-code syntax) this tool re-reads the referenced staged
floorsheet, reproduces the exception from raw bytes, and records diff magnitude
and occurrence facts. It does NOT admit, repair, or reclassify canonical data;
reproduced exceptions remain QUARANTINED_EXCEPTION pending official correction.

Research-only: admitted_records=0, production_activation=false.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import platform
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-01"
P266_CSV = EV / "p266_gap_inventory_2015_2016_2026-12-01.csv"
OUT_JSON = EV / f"p270_contract_exception_revalidation_{STAMP}.json"
OUT_CSV = EV / f"p270_contract_exception_revalidation_{STAMP}.csv"
DEFAULT_ARCHIVE_ROOT = Path("/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data")

REASON_RE = re.compile(r"^(?P<exc>[A-Z_]+) in (?P<path>\S+) row\s*(?P<row>\d*)")
BROKER_RE = re.compile(r"\d+(?:\.0+)?")


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dec(v):
    try:
        t = str(v).replace(",", "").replace('"', "").strip()
        if t == "":
            return None
        d = Decimal(t)
        return d if d.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def norm_contract_id(cid) -> str:
    cid = str(cid).strip()
    return re.sub(r"\.0+$", "", cid.split(".")[0] if "." in cid else cid)


def broker_code_ok(s) -> bool:
    t = str(s).strip()
    if not BROKER_RE.fullmatch(t):
        return False
    try:
        n = Decimal(t)
    except InvalidOperation:
        return False
    return n == n.to_integral_value() and 1 <= int(n) <= 999


def parse_reason(reason: str):
    m = REASON_RE.match(reason.strip())
    if not m:
        return {"exception_type": "", "source_file": "", "row_number": 0}
    return {"exception_type": m.group("exc"), "source_file": m.group("path"),
            "row_number": int(m.group("row")) if m.group("row") else 0}


def load_gap_rows():
    rows = []
    for r in csv.DictReader(P266_CSV.open(newline="")):
        if r["category"] != "CONTRACT_ROW_EXCEPTION":
            continue
        if r["status"] != "UNRESOLVED":
            continue
        info = parse_reason(r["reason_missing_or_disputed"])
        rows.append({**r, **info})
    return rows


def read_floorsheet_lines(path: Path):
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    rows = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        if line_no == 1:
            continue
        if not line.strip():
            continue
        try:
            row = next(csv.reader(io.StringIO(line)))
        except Exception:
            row = line.split(",")
        rows.append({"line": line_no, "row": row})
    return rows


def revalidate(archive_root: Path, gap_rows):
    by_file = defaultdict(list)
    for r in gap_rows:
        by_file[r["source_file"]].append(r)
    file_cache = {}
    results = []
    for source_file, items in sorted(by_file.items()):
        path = archive_root / source_file
        if not path.is_file():
            for r in items:
                results.append({**r, "reproduced": False,
                                "revalidation": "SOURCE_FILE_MISSING",
                                "proposed_status": "INVESTIGATE_NOT_REPRODUCED"})
            continue
        if source_file not in file_cache:
            lines = read_floorsheet_lines(path)
            by_line = {x["line"]: x["row"] for x in lines}
            by_contract = defaultdict(list)
            for x in lines:
                row = x["row"]
                if len(row) >= 9:
                    by_contract[norm_contract_id(row[1])].append(
                        {"line": x["line"], "row": row})
            file_cache[source_file] = {
                "path": path, "by_line": by_line, "by_contract": by_contract,
                "sha256": sha256_file(path), "bytes": path.stat().st_size,
                "data_rows": len(lines),
            }
        fc = file_cache[source_file]
        for r in items:
            exc = r["exception_type"]
            cid = r["gap_id"].rsplit("-", 1)[-1]
            out = {**r, "source_sha256": fc["sha256"], "source_bytes": fc["bytes"],
                   "reproduced": False, "proposed_status": "INVESTIGATE_NOT_REPRODUCED"}
            if exc == "AMOUNT_ARITHMETIC_MISMATCH":
                row = fc["by_line"].get(r["row_number"])
                if row and len(row) >= 9 and norm_contract_id(row[1]) == cid:
                    qty, rate, amt = dec(row[5]), dec(row[6]), dec(row[7])
                    if qty is not None and rate is not None and amt is not None:
                        diff = amt - qty * rate
                        m = re.search(r"diff=(-?[0-9.]+)", r["actual_value"])
                        ledgered = Decimal(m.group(1)) if m else None
                        reproduced = ledgered is not None and abs(diff - ledgered) <= Decimal("0.01")
                        ad = abs(diff)
                        bucket = ("SUB_UNIT" if ad <= Decimal("0.5")
                                  else "SMALL" if ad <= Decimal("2") else "MATERIAL")
                        out.update({
                            "reproduced": reproduced,
                            "revalidation": "ROW_REPRODUCED" if reproduced else "ROW_DIFFERS",
                            "qty": str(qty), "rate": str(rate), "amount": str(amt),
                            "recomputed_diff": str(diff),
                            "ledgered_diff": str(ledgered) if ledgered is not None else "",
                            "diff_abs": str(ad), "diff_bucket": bucket,
                            "symbol_match": row[2].strip() == r["symbol"],
                            "proposed_status": "QUARANTINE_CONFIRMED" if reproduced else "INVESTIGATE_NOT_REPRODUCED",
                        })
            elif exc == "CONTRACT_ID_DUPLICATE":
                occ = fc["by_contract"].get(cid, [])
                if occ:
                    rowsig = [tuple(x["row"][1:]) for x in occ]
                    identical = len(set(rowsig)) == 1
                    out.update({
                        "reproduced": len(occ) >= 2,
                        "revalidation": "DUPLICATE_CONFIRMED" if len(occ) >= 2 else "SINGLE_OCCURRENCE",
                        "occurrences": len(occ),
                        "line_numbers": "|".join(str(x["line"]) for x in occ),
                        "identical_rows": identical,
                        "proposed_status": "QUARANTINE_CONFIRMED" if len(occ) >= 2 else "INVESTIGATE_NOT_REPRODUCED",
                    })
            elif exc == "BROKER_CODE_SYNTAX_FAIL":
                row = fc["by_line"].get(r["row_number"])
                if row and len(row) >= 9 and norm_contract_id(row[1]) == cid:
                    buyer_ok = broker_code_ok(row[3])
                    seller_ok = broker_code_ok(row[4])
                    reproduced = not (buyer_ok and seller_ok)
                    out.update({
                        "reproduced": reproduced,
                        "revalidation": "BROKER_FAIL_REPRODUCED" if reproduced else "BROKER_NOW_VALID",
                        "buyer": row[3].strip(), "seller": row[4].strip(),
                        "buyer_ok": buyer_ok, "seller_ok": seller_ok,
                        "proposed_status": "QUARANTINE_CONFIRMED" if reproduced else "INVESTIGATE_NOT_REPRODUCED",
                    })
            results.append(out)
    return results, file_cache


def run(archive_root: Path):
    gaps = load_gap_rows()
    results, file_cache = revalidate(archive_root, gaps)
    reproduced = sum(1 for r in results if r["reproduced"])
    buckets = defaultdict(int)
    for r in results:
        if r["exception_type"] == "AMOUNT_ARITHMETIC_MISMATCH" and r["reproduced"]:
            buckets[r.get("diff_bucket", "UNKNOWN")] += 1
    summary = {
        "artifact": "p270_contract_exception_revalidation",
        "generated_at": STAMP, "run_at": utcnow(),
        "command": " ".join(["python3", "tools/p270_contract_exception_revalidation.py", "run"] + sys.argv[1:]),
        "python_version": platform.python_version(), "platform": platform.platform(),
        "archive_root": str(archive_root),
        "inputs": {"p266_csv_sha256": sha256_file(P266_CSV) if P266_CSV.is_file() else ""},
        "scope": {"category": "CONTRACT_ROW_EXCEPTION", "owner": "devin",
                  "status": "UNRESOLVED", "gap_rows": len(gaps)},
        "totals": {"gap_rows": len(results), "reproduced": reproduced,
                   "not_reproduced": len(results) - reproduced,
                   "quarantine_confirmed": sum(1 for r in results if r["proposed_status"] == "QUARANTINE_CONFIRMED"),
                   "investigate": sum(1 for r in results if r["proposed_status"] == "INVESTIGATE_NOT_REPRODUCED"),
                   "admitted_records": 0},
        "by_exception_type": {},
        "amount_diff_buckets": dict(buckets),
        "files": {k: {"sha256": v["sha256"], "bytes": v["bytes"],
                      "data_rows": v["data_rows"]} for k, v in file_cache.items()},
        "constraints": [
            "revalidation of raw staged bytes only; no canonical admission",
            "reproduced exceptions remain QUARANTINED_EXCEPTION pending official floorsheet correction",
            "amount diffs are recorded for prioritization; sub-unit diffs are not auto-admitted",
            "OHLCV_RECONCILIATION_CONFLICT (1352) remains blocked on official NEPSE daily-summary controls",
        ],
        "admitted_records": 0, "production_activation": False,
        "results": results,
    }
    from collections import Counter
    summary["by_exception_type"] = dict(Counter(r["exception_type"] for r in results))
    OUT_JSON.write_text(json.dumps(summary, indent=1, default=str) + "\n")
    fields = ["gap_id", "category", "trade_date", "symbol", "exception_type",
              "source_file", "row_number", "reproduced", "revalidation",
              "qty", "rate", "amount", "recomputed_diff", "ledgered_diff",
              "diff_abs", "diff_bucket", "occurrences", "line_numbers",
              "identical_rows", "buyer", "seller", "buyer_ok", "seller_ok",
              "symbol_match", "source_sha256", "proposed_status", "admitted_records"]
    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in results:
            w.writerow({**r, "admitted_records": 0})
    return summary


def validate():
    d = json.loads(OUT_JSON.read_text())
    assert d["admitted_records"] == 0 and d["production_activation"] is False
    assert d["scope"]["gap_rows"] == 378
    assert d["totals"]["gap_rows"] == 378
    assert d["totals"]["reproduced"] == 378
    with OUT_CSV.open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 378
    assert all(r["admitted_records"] == "0" for r in rows)
    assert all(r["reproduced"] == "True" for r in rows)
    return {"gap_rows": 378, "reproduced": d["totals"]["reproduced"],
            "diff_buckets": d["amount_diff_buckets"], "admitted_records": 0}


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--archive-root", default=str(DEFAULT_ARCHIVE_ROOT))
    sub.add_parser("validate")
    args = ap.parse_args(argv)
    if args.cmd == "validate":
        print(json.dumps(validate(), sort_keys=True))
        return 0
    rep = run(Path(args.archive_root).expanduser().resolve())
    print(json.dumps(rep["totals"], sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
