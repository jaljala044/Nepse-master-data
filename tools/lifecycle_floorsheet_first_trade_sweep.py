#!/usr/bin/env python3
"""Lifecycle sweep: first positive-volume contract date per equity symbol
across all staged floorsheet lineages, with contract-level validation.

Evidence safeguard (per project provenance rules): floorsheet contract
records from Kaggle/HF/mirror publishers are exchange-origin *content* but
NOT authenticated primary captures. A symbol is classified
Official daily price/volume captures can corroborate daily activity but
do not alone certify a first executed contract. The primary execution tier
is reserved for authenticated exchange-origin contract-level evidence.

Per file: SHA-256 pinned. Per first-date contract set: contract-ID
date-prefix match, qty>0, rate>0, amount ~= qty*rate, unique IDs,
derived H/L/V emitted for downstream OHLCV comparison.

Inputs (all under data/staging unless noted):
  nepse_historical_floorsheet/          NEPSE historical zip mirror (CSV)
  hf_floorsheet/                        HF dataset (csv.gz)
  ra jeevpaudel -> ra jeevpaudel_floorsheet_raw/data/floorsheet/  (CSV)
  chukul_floorsheet/bydate/             Chukul floorsheet API (JSON)
  yonepse_floorsheet_{gaps,tail}/       Yonepse API (JSON, stockId->symbol map)
  nepse_floorsheet_monthly/             monthly aggregates (CSV)
  samir_floorsheet_2026-04/, samir_repo_floorsheet/, mazinod13_floorsheet/
  evidence/pr469_baseline/...lifecycle...csv   lifecycle valid_from
  ../nepse-elite-ai-scanner-pro/data/evidence/raw/nepse/daily-security-prices/
                                        authenticated exchange captures

Outputs: evidence/lifecycle_floorsheet_first_trade_sweep_<stamp>.{json,csv}
"""
import argparse
import csv
from datetime import date
import gzip
import hashlib
import io
import json
import re
from collections import defaultdict
from pathlib import Path

DATE_MISMATCH_COUNTS = defaultdict(int)

LINEAGES = {
    "nepse_historical_zip": "data/staging/nepse_historical_floorsheet",
    "hf_urekmazino69": "data/staging/hf_floorsheet",
    "rajeevpaudel": "data/staging/rajeevpaudel_floorsheet_raw/data/floorsheet",
    "chukul_api": "data/staging/chukul_floorsheet/bydate",
    "yonepse_api_gaps": "data/staging/yonepse_floorsheet_gaps",
    "yonepse_api_tail": "data/staging/yonepse_floorsheet_tail",
    "nepse_floorsheet_monthly": "data/staging/nepse_floorsheet_monthly",
    "samir_2026_04": "data/staging/samir_floorsheet_2026-04",
    "samir_repo": "data/staging/samir_repo_floorsheet",
    "mazinod13": "data/staging/mazinod13_floorsheet",
}

# (symbol_index_or_None, contract_index, qty_index, rate_index,
#  amount_index, file_date_or_rowdate_index, needs_date_in_contract)
# symbol_index None => resolve via stockId map (yonepse)
ADAPTERS = {
    "nepse_historical_zip": dict(kind="csv", sym=2, contract=1, qty=5,
                                 rate=6, amount=7, skip_header=1),
    "hf_urekmazino69": dict(kind="csvgz", sym=3, contract=0, qty=7,
                            rate=8, amount=9, skip_header=1),
    "rajeevpaudel": dict(kind="csv", sym=2, contract=1, qty=5, rate=6,
                         amount=7, skip_header=1, date_col=0),
    "chukul_api": dict(kind="chukul_json",),
    "yonepse_api_gaps": dict(kind="yonepse_json",),
    "yonepse_api_tail": dict(kind="yonepse_json",),
    "nepse_floorsheet_monthly": dict(kind="csv", sym=3, contract=2, qty=6,
                                     rate=7, amount=8, skip_header=1,
                                     quoted=True),
    "samir_2026_04": dict(kind="csv", sym=3, contract=2, qty=6, rate=7,
                          amount=8, skip_header=1, quoted=True),
    "samir_repo": dict(kind="csv", sym=3, contract=2, qty=6, rate=7,
                        amount=8, skip_header=1, quoted=True),
    "mazinod13": dict(kind="csv", sym=3, contract=0, qty=10, rate=11,
                      amount=12, skip_header=1, date_col=1),
}

def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def clean_num(s: str) -> float:
    return float(str(s).replace(",", "").replace('"', "").strip())


def normalize_trade_date(value: str) -> str:
    """Return an ISO session date or empty string for invalid input."""
    raw = str(value or "").strip()
    candidate = raw[:10].replace("/", "-")
    try:
        return date.fromisoformat(candidate).isoformat()
    except ValueError:
        return ""


def file_trade_date(path: Path, adapter: dict) -> str:
    """Extract YYYY-MM-DD from filename or parent dir name."""
    name = path.name
    m = re.search(r"(20\d{2})[-_](\d{2})[-_](\d{2})", name)
    if m:
        return "-".join(m.groups())
    m = re.search(r"(20\d{2})/(\d{2})/(\d{2})", str(path))
    if m:
        return "-".join(m.groups())
    m = re.search(r"(20\d{2})-(\d{2})-(\d{2})", str(path.parent))
    if m:
        return "-".join(m.groups())
    return ""


def validate_contracts(contracts: list) -> dict:
    """Contract-level validation for one symbol-day."""
    n = len(contracts)
    if n == 0:
        return {"contracts": 0}
    ids = [c[1] for c in contracts]
    # contract IDs embed the session date as YYYYMMDD prefix
    id_ok = sum(1 for c in contracts
                if c[5] and str(c[1]).startswith(c[5].replace("-", "")))
    qty_pos = sum(1 for c in contracts if c[2] and c[2] > 0)
    rate_pos = sum(1 for c in contracts if c[3] and c[3] > 0)
    amt_ok = sum(1 for c in contracts
                 if c[2] and c[3] and c[4]
                 and abs(c[4] - c[2] * c[3]) <= max(1.0, 0.01 * c[4]))
    rates = [c[3] for c in contracts if c[3] and c[3] > 0]
    qtys = [c[2] for c in contracts if c[2] and c[2] > 0]
    return {
        "contracts": n,
        "unique_contract_ids": len(set(ids)) == n,
        "contract_id_date_prefix_rows": id_ok,
        "qty_positive_rows": qty_pos,
        "rate_positive_rows": rate_pos,
        "amount_arithmetic_rows": amt_ok,
        "price_min": min(rates) if rates else "",
        "price_max": max(rates) if rates else "",
        "volume": (int(sum(qtys)) if qtys and all(
            float(q).is_integer() for q in qtys) else sum(qtys)) if qtys else "",
        "validation_pass": (len(set(ids)) == n and all(str(x).strip() for x in ids)
                            and id_ok == n and qty_pos == n and rate_pos == n
                            and amt_ok == n),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--stamp", default="2026-11-29")
    ap.add_argument("--official-prices",
                    default="../nepse-elite-ai-scanner-pro/data/evidence/raw/"
                            "nepse/daily-security-prices")
    args = ap.parse_args()
    root = Path(args.root)
    ev = root / "evidence"

    life_path = ev / f"pr469_baseline/nepse_equity_lifecycle_coverage_input_2026-11-26.csv"
    if not life_path.is_file():
        raise SystemExit(f"missing {life_path}")
    lifecycle = {r["symbol"]: r for r in csv.DictReader(open(life_path, newline=""))}
    targets = {s for s, r in lifecycle.items() if r["instrument_type"] == "equity"}

    # Pin baseline and stock-ID mapping inputs alongside every scanned source file.
    input_files = [{
        "lineage": "lifecycle_baseline", "path": life_path.relative_to(root).as_posix(),
        "bytes": life_path.stat().st_size, "sha256": sha256_bytes(life_path.read_bytes()),
    }]
    stock_map = {}
    for lg in ("yonepse_api_gaps", "yonepse_api_tail"):
        p = root / LINEAGES[lg] / "stocks.json"
        if p.is_file():
            raw_map = p.read_bytes()
            input_files.append({"lineage": lg + "_stock_map", "path": p.relative_to(root).as_posix(),
                                "bytes": len(raw_map), "sha256": sha256_bytes(raw_map)})
            for sid, v in json.loads(raw_map).items():
                stock_map[sid] = v

    # earliest (date -> contract list) per (lineage, symbol); we only need
    # the earliest date per lineage, but must buffer contracts of the
    # earliest seen date — store first-date contracts only.
    best = {}  # (lineage, symbol) -> {"date": d, "contracts": [...]}
    file_pins = {}  # lineage -> {relpath: sha}
    files_seen = defaultdict(int)

    for lineage, rel in LINEAGES.items():
        base = root / rel
        if not base.is_dir():
            continue
        adapter = ADAPTERS[lineage]
        kind = adapter["kind"]
        if kind in ("csv",):
            paths = sorted(p for p in base.rglob("*.csv"))
        elif kind == "csvgz":
            paths = sorted(p for p in base.rglob("*.csv.gz"))
        else:
            paths = sorted(p for p in base.rglob("*.json")
                           if p.name != "stocks.json")
        for path in paths:
            data = None
            # hash raw bytes once
            try:
                if path.suffix == ".gz":
                    raw = path.read_bytes()
                else:
                    raw = path.read_bytes()
            except OSError:
                continue
            digest = sha256_bytes(raw)
            relpath = path.relative_to(root).as_posix()
            input_files.append({"lineage": lineage, "path": relpath,
                                "bytes": len(raw), "sha256": digest})
            files_seen[lineage] += 1
            # parse from bytes (cheap re-wrap for csv kinds)
            for sym, contract, qty, rate, amount, fdate in _iter_from_bytes(
                    raw, path, lineage, adapter, stock_map):
                if sym not in targets:
                    continue
                key = (lineage, sym)
                cur = best.get(key)
                if cur is None or fdate < cur["date"]:
                    best[key] = {"date": fdate,
                                 "contracts": [(sym, contract, qty, rate, amount, fdate)],
                                 "file": relpath, "sha256": digest,
                                 "files": {relpath: digest}}
                elif fdate == cur["date"]:
                    cur["contracts"].append((sym, contract, qty, rate, amount, fdate))
                    cur.setdefault("files", {})[relpath] = digest
        print(f"{lineage}: {files_seen[lineage]} files", flush=True)

    # per-symbol rollup
    sym_dates = defaultdict(list)  # symbol -> [(lineage, date)]
    for (lg, sym), rec in best.items():
        sym_dates[sym].append((lg, rec["date"]))

    # Official daily price/volume can corroborate activity, but is not a
    # raw execution-contract record and cannot certify first execution.
    official = defaultdict(set)
    op = ev / "nepse_daily_security_prices_2026-11-19_24.csv"
    if op.is_file():
        raw_official = op.read_bytes()
        input_files.append({"lineage": "nepse_official_daily_price_volume",
                            "path": op.relative_to(root).as_posix(),
                            "bytes": len(raw_official), "sha256": sha256_bytes(raw_official)})
        for r in csv.DictReader(io.StringIO(raw_official.decode("utf-8-sig"))):
            if r["symbol"] in targets:
                try:
                    if float(r["volume"]) > 0:
                        official[r["symbol"]].add(r["trade_date"])
                except ValueError:
                    pass

    out_rows = []
    for sym in sorted(targets):
        life = lifecycle[sym]
        lv = life["valid_from"]
        entries = [(lg, d, best[(lg, sym)]) for lg, d in sym_dates.get(sym, [])]
        entries.sort(key=lambda x: x[1])
        if not entries:
            out_rows.append({
                "symbol": sym, "security_id": life["security_id"],
                "lifecycle_valid_from": lv,
                "lifecycle_status": life["valid_from_evidence_status"],
                "earliest_contract_date": "", "lineages_at_earliest": "",
                "n_contracts": "", "price_min": "", "price_max": "",
                "volume": "", "contract_validation": "",
                "official_daily_activity_corroborates": "",
                "tier": "NO_FLOORSHEET_COVERAGE",
                "lifecycle_relation": ("NO_LIFECYCLE" if not lv else "UNCHECKED"),
            })
            continue
        earliest = entries[0][1]
        at_earliest = [e for e in entries if e[1] == earliest]
        # merge contracts across lineages at earliest date
        merged = []
        for lg, d, rec in at_earliest:
            merged += rec["contracts"]
        stats = validate_contracts(merged)
        # lineage agreement: which lineages have earliest == global earliest
        agreeing = sorted({lg for lg, d, _ in at_earliest})
        # official primary check
        off_hit = earliest in official.get(sym, set())
        if off_hit:
            tier = "OFFICIAL_DAILY_ACTIVITY_CORROBORATED"
        elif len(agreeing) >= 2:
            tier = "CONTRACT_TAPE_MULTI_LINEAGE_AGREE"
        elif stats.get("validation_pass"):
            tier = "CONTRACT_TAPE_SINGLE_LINEAGE"
        else:
            tier = "CONTRACT_TAPE_UNVALIDATED"
        if lv:
            rel = ("AGREES_VALID_FROM" if lv == earliest
                   else "EARLIER_THAN_LIFECYCLE" if earliest < lv
                   else "LATER_THAN_LIFECYCLE")
        else:
            rel = "LIFECYCLE_BLANK"
        pins = ";".join(
            f"{lg}:{path}:{digest}"
            for lg, d, rec in at_earliest
            for path, digest in sorted(rec.get("files", {rec["file"]: rec["sha256"]}).items())
        )
        out_rows.append({
            "symbol": sym, "security_id": life["security_id"],
            "lifecycle_valid_from": lv,
            "lifecycle_status": life["valid_from_evidence_status"],
            "earliest_contract_date": earliest,
            "lineages_at_earliest": "|".join(agreeing),
            "lineage_first_dates": ";".join(f"{lg}={d}" for lg, d, _ in entries),
            "n_contracts": stats.get("contracts", ""),
            "price_min": stats.get("price_min", ""),
            "price_max": stats.get("price_max", ""),
            "volume": stats.get("volume", ""),
            "contract_validation": "PASS" if stats.get("validation_pass") else "FAIL",
            "official_daily_activity_corroborates": "yes" if off_hit else "no",
            "first_date_file_pins": pins,
            "tier": tier,
            "lifecycle_relation": rel,
        })

    out_csv = ev / f"lifecycle_floorsheet_first_trade_sweep_{args.stamp}.csv"
    fields = list(out_rows[0]) if out_rows else ["symbol"]
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)

    from collections import Counter
    input_manifest = {"kind": "lifecycle_floorsheet_input_manifest_v1",
                      "stamp": args.stamp, "files_scanned": len(input_files),
                      "files": input_files, "date_mismatch_rows": dict(DATE_MISMATCH_COUNTS)}
    input_manifest_path = ev / f"lifecycle_floorsheet_input_manifest_{args.stamp}.json"
    input_manifest_path.write_text(json.dumps(input_manifest, indent=2) + "\n")
    manifest = {
        "kind": "lifecycle_floorsheet_first_trade_sweep",
        "stamp": args.stamp,
        "symbols": len(out_rows),
        "input_manifest": input_manifest_path.name,
        "input_manifest_sha256": sha256_bytes(input_manifest_path.read_bytes()),
        "lineages": {lg: {"files": files_seen[lg],
                          "dir": LINEAGES[lg]} for lg in LINEAGES},
        "tier_counts": dict(Counter(r["tier"] for r in out_rows)),
        "relation_counts": dict(Counter(r["lifecycle_relation"] for r in out_rows)),
        "csv": out_csv.name,
        "csv_sha256": sha256_bytes(out_csv.read_bytes()),
        "admitted_records": 0,
        "note": ("Contract tape from mirror publishers is exchange-origin "
                 "content but not authenticated primary; "
                 "PRIMARY_EXECUTION_VERIFIED requires pinned NEPSE official "
                 "capture coverage of the first-trade date."),
    }
    out_json = ev / f"lifecycle_floorsheet_first_trade_sweep_{args.stamp}.json"
    out_json.write_text(json.dumps(manifest, indent=1) + "\n")
    print(json.dumps({"tiers": manifest["tier_counts"],
                      "relations": manifest["relation_counts"]}, indent=1))
    return 0


def _iter_from_bytes(raw: bytes, path: Path, lineage: str, adapter: dict,
                     stock_map: dict):
    """Parse contracts from already-read bytes (single IO pass)."""
    fdate = file_trade_date(path, adapter)
    kind = adapter["kind"]
    try:
        if kind == "csv":
            text = raw.decode("utf-8-sig", errors="replace")
        elif kind == "csvgz":
            text = gzip.decompress(raw).decode("utf-8-sig", errors="replace")
        elif kind == "chukul_json":
            for r in json.loads(raw):
                yield (r.get("symbol", ""), str(r.get("transaction", "")),
                       r.get("quantity"), r.get("rate"), r.get("amount"),
                       fdate)
            return
        elif kind == "yonepse_json":
            doc = json.loads(raw)
            day = normalize_trade_date(doc.get("date") or fdate)
            if fdate and day and normalize_trade_date(fdate) != day:
                DATE_MISMATCH_COUNTS[lineage] += len(doc.get("transactions", []))
                return
            for t in doc.get("transactions", []):
                sid = str(t[1])
                sym = (stock_map.get(sid) or {}).get("symbol", "")
                yield (sym, str(t[0]), t[4], t[5], t[6], day)
            return
        else:
            return
    except (ValueError, json.JSONDecodeError, EOFError, OSError):
        return
    rdr = csv.reader(io.StringIO(text))
    for i, row in enumerate(rdr):
        if i < adapter.get("skip_header", 0) or len(row) <= adapter["amount"]:
            continue
        try:
            sym = row[adapter["sym"]].strip()
            contract = row[adapter["contract"]].strip()
            qty = clean_num(row[adapter["qty"]])
            rate = clean_num(row[adapter["rate"]])
            amount = clean_num(row[adapter["amount"]])
            row_date = fdate
            if "date_col" in adapter:
                normalized_row_date = normalize_trade_date(row[adapter["date_col"]])
                if not normalized_row_date or (fdate and normalize_trade_date(fdate) != normalized_row_date):
                    DATE_MISMATCH_COUNTS[lineage] += 1
                    continue
                row_date = normalized_row_date
        except (ValueError, IndexError):
            continue
        if sym:
            yield (sym, contract, qty, rate, amount, row_date)


if __name__ == "__main__":
    raise SystemExit(main())
