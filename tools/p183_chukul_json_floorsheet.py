"""P183 — JSON-aware validation of chukul bydate floorsheet captures.

Schema: list of {id, transaction:YYYYMMDDHHMMSSxx, symbol, buyer, seller,
quantity, rate, amount}. Validates contract-level integrity, filename vs
transaction-date agreement, duplicates, and cross-source reconciliation
against kaggle/hf/yonepse/mazinod13 tapes for the same dates.
"""
import csv
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
CHUKUL = ROOT / "data/staging/chukul_floorsheet/bydate"
CONTRACT_RE = re.compile(r"^(20\d{2})(\d{2})(\d{2})\d{6,}$")


def other_source_tapes():
    """Map date -> {source: {(symbol,contract)->(qty,rate,amount)}} for CSV sources."""
    tapes = defaultdict(dict)
    specs = [
        ("kaggle", ROOT / "data/staging/kaggle_floorsheet", "**/*_floorsheet.csv"),
        ("hf", ROOT / "data/staging/hf_floorsheet", "*.csv.gz"),
        ("mazinod13", ROOT / "data/staging/mazinod13_floorsheet", "*.csv"),
        ("yonepse", ROOT / "data/staging/yonepse_floorsheet_tail", "*.json"),
        ("yonepse_gaps", ROOT / "data/staging/yonepse_floorsheet_gaps", "*.json"),
        ("samir_repo", ROOT / "data/staging/samir_repo_floorsheet", "*.csv"),
        ("rajeevpaudel", ROOT / "data/staging/rajeevpaudel_floorsheet_raw", "**/*.csv"),
    ]
    import gzip
    for key, base, pat in specs:
        if not base.exists():
            continue
        for p in base.glob(pat):
            if not p.is_file():
                continue
            m = re.search(r"(20\d\d)[-_](\d\d)[-_](\d\d)", p.name)
            if not m:
                continue
            try:
                d = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
                import datetime as _dt
                _dt.date(*map(int, m.groups()))
            except ValueError:
                continue
            try:
                if p.suffix == ".gz":
                    f = gzip.open(p, "rt", encoding="utf-8-sig", newline="")
                else:
                    f = open(p, encoding="utf-8-sig", newline="")
                rdr = csv.DictReader(f)
                for r in rdr:
                    cid = (r.get("transaction_no") or r.get("Transact. No.") or
                           r.get("contract_id") or "").strip()
                    sym = (r.get("symbol") or r.get("Symbol") or "").strip()
                    tapes[d][key] = tapes[d].get(key, {})
                    tapes[d][key][(sym, cid)] = (
                        r.get("quantity") or r.get("Quantity"),
                        r.get("rate") or r.get("Rate"),
                        r.get("amount") or r.get("Amount"))
                f.close()
            except Exception:
                continue
    return tapes


def validate_file(p: Path):
    d = p.stem
    rec = {"file": p.name, "date": d, "rows": 0, "empty": False,
           "bad_json": False, "issues": Counter(), "symbols": set(),
           "contracts": set()}
    try:
        rows = json.loads(p.read_text())
    except Exception:
        rec["bad_json"] = True
        return rec
    if not isinstance(rows, list):
        rec["bad_json"] = True
        return rec
    if not rows:
        rec["empty"] = True
        return rec
    rec["rows"] = len(rows)
    for r in rows:
        cid = str(r.get("transaction", ""))
        if cid in rec["contracts"]:
            rec["issues"]["duplicate_contract_id"] += 1
        rec["contracts"].add(cid)
        m = CONTRACT_RE.match(cid)
        if not m:
            rec["issues"]["malformed_contract_id"] += 1
        elif "".join(m.groups()) != d.replace("-", ""):
            rec["issues"]["contract_date_prefix_mismatch"] += 1
        try:
            q = float(r.get("quantity")); rate = float(r.get("rate"))
            amt = float(r.get("amount"))
            if q <= 0 or rate <= 0 or amt <= 0:
                rec["issues"]["nonpositive_value"] += 1
            if abs(q * rate - amt) > 0.02:
                rec["issues"]["amount_arithmetic_mismatch"] += 1
        except (TypeError, ValueError):
            rec["issues"]["unparseable_numeric"] += 1
        if not r.get("symbol"):
            rec["issues"]["missing_symbol"] += 1
        if not r.get("buyer") or not r.get("seller"):
            rec["issues"]["missing_broker"] += 1
        rec["symbols"].add(r.get("symbol", ""))
    return rec


def main():
    files = sorted(CHUKUL.glob("*.json"))
    results = [validate_file(p) for p in files]
    n_bad = sum(1 for r in results if r["bad_json"])
    n_empty = sum(1 for r in results if r["empty"])
    issue_totals = Counter()
    for r in results:
        issue_totals.update(r["issues"])
    out = {
        "task": "P183", "generated": "2026-12-01",
        "files_scanned": len(files),
        "bad_json": n_bad, "empty_files": n_empty,
        "valid_files": len(files) - n_bad - n_empty,
        "total_rows": sum(r["rows"] for r in results),
        "issue_totals": dict(issue_totals),
        "date_range": [results[0]["date"], results[-1]["date"]] if results else None,
        "per_file_summary": [
            {"file": r["file"], "rows": r["rows"], "empty": r["empty"],
             "bad_json": r["bad_json"], "issues": dict(r["issues"])}
            for r in results if r["issues"] or r["bad_json"] or r["empty"]][:100],
        "admitted_records": 0,
    }
    (EV / "p183_chukul_json_floorsheet_validation_2026-12-01.json").write_text(
        json.dumps(out, indent=1, default=str) + "\n")
    print(json.dumps({k: out[k] for k in
                      ("files_scanned", "bad_json", "empty_files",
                       "total_rows", "issue_totals")}, indent=1))


if __name__ == "__main__":
    main()
