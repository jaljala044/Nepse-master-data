"""P190 — cross-source floorsheet reconciliation: chukul bydate JSON tapes
vs kaggle/hf/yonepse/mazinod13 CSV tapes for overlapping dates (2023+).

Contract-level comparison on shared (symbol, contract_id) keys; per-source
per-date match statistics. Mirrors within same lineage are noted, not
counted as independent.
"""
import csv
import gzip
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
CHUKUL = ROOT / "data/staging/chukul_floorsheet/bydate"

LINEAGE = {
    "chukul_bydate": "chukul_independent",
    "kaggle": "merolagani_csv_lineage",
    "hf": "urekmazino_hf",
    "yonepse": "yonepse_shubhamnpk",
    "yonepse_gaps": "yonepse_shubhamnpk",
    "mazinod13": "mazinod13",
    "samir_repo": "samirwagle",
    "rajeevpaudel": "merolagani_csv_lineage",
}


def csv_tape(path):
    """Return {(symbol, contract): (qty, rate, amount)} from a floorsheet file."""
    out = {}
    try:
        f = gzip.open(path, "rt", encoding="utf-8-sig", newline="") \
            if path.suffix == ".gz" else open(path, encoding="utf-8-sig",
                                            newline="")
        for r in csv.DictReader(f):
            sym = (r.get("symbol") or r.get("Symbol") or "").strip()
            cid = (r.get("transaction_no") or r.get("Transact. No.") or
                   r.get("contract_id") or "").strip()
            if not sym or not cid:
                continue
            try:
                out[(sym, cid)] = (float(r.get("quantity") or r.get("Quantity") or 0),
                                   float(r.get("rate") or r.get("Rate") or 0),
                                   float(r.get("amount") or r.get("Amount") or 0))
            except (ValueError, TypeError):
                continue
        f.close()
    except Exception:
        pass
    return out


def chukul_tape(path):
    out = {}
    try:
        for r in json.loads(path.read_text()):
            sym = str(r.get("symbol", "")).strip()
            cid = str(r.get("transaction", "")).strip()
            if not sym or not cid:
                continue
            try:
                out[(sym, cid)] = (float(r["quantity"]), float(r["rate"]),
                                   float(r["amount"]))
            except (KeyError, TypeError, ValueError):
                continue
    except Exception:
        pass
    return out


def file_date(p):
    m = re.search(r"(20\d\d)[-_](\d\d)[-_](\d\d)", p.name)
    if not m:
        return ""
    try:
        import datetime as dt
        return dt.date(*map(int, m.groups())).isoformat()
    except ValueError:
        return ""


def main():
    # index CSV-source files by date
    csv_by_date = defaultdict(list)   # date -> [(source, path)]
    specs = [
        ("kaggle", ROOT / "data/staging/kaggle_floorsheet", "**/*_floorsheet.csv"),
        ("hf", ROOT / "data/staging/hf_floorsheet", "*.csv.gz"),
        ("mazinod13", ROOT / "data/staging/mazinod13_floorsheet", "*.csv"),
        ("yonepse", ROOT / "data/staging/yonepse_floorsheet_tail", "*.json"),
        ("yonepse_gaps", ROOT / "data/staging/yonepse_floorsheet_gaps", "*.json"),
        ("samir_repo", ROOT / "data/staging/samir_repo_floorsheet", "*.csv"),
        ("rajeevpaudel", ROOT / "data/staging/rajeevpaudel_floorsheet_raw", "**/*.csv"),
    ]
    for key, base, pat in specs:
        if not base.exists():
            continue
        for p in base.glob(pat):
            if p.is_file():
                d = file_date(p)
                if d:
                    csv_by_date[d].append((key, p))

    chukul_files = {file_date(p): p for p in CHUKUL.glob("*.json")
                    if file_date(p)}
    overlap = sorted(set(chukul_files) & set(csv_by_date))

    per_source = defaultdict(lambda: Counter())
    detail_rows = []
    for d in overlap:
        ct = chukul_tape(chukul_files[d])
        if not ct:
            per_source["__chukul_empty__"]["dates"] += 1
            continue
        for src, p in csv_by_date[d]:
            st = csv_tape(p)
            if not st:
                continue
            shared = set(ct) & set(st)
            if not shared:
                per_source[src]["no_shared_contracts"] += 1
                continue
            exact = sum(1 for k in shared
                        if ct[k] == st[k])
            qty_rate = sum(1 for k in shared
                           if abs(ct[k][0] - st[k][0]) < 1e-9 and
                           abs(ct[k][1] - st[k][1]) < 1e-9)
            per_source[src]["dates_compared"] += 1
            per_source[src]["shared_contracts"] += len(shared)
            per_source[src]["exact_matches"] += exact
            per_source[src]["qty_rate_matches"] += qty_rate
            per_source[src]["mismatched"] += len(shared) - exact
            detail_rows.append({
                "date": d, "vs_source": src,
                "lineage": LINEAGE.get(src), "chukul_rows": len(ct),
                "other_rows": len(st), "shared": len(shared),
                "exact": exact, "mismatched": len(shared) - exact,
                "chukul_only": len(ct) - len(shared),
                "other_only": len(st) - len(shared)})
    out = {
        "task": "P190", "generated": "2026-12-01",
        "chukul_files": len(chukul_files),
        "overlap_dates_with_csv_sources": len(overlap),
        "per_source_vs_chukul": {k: dict(v) for k, v in per_source.items()},
        "lineage_note": "same-lineage sources (kaggle/rajeevpaudel = "
                        "merolagani_csv) compared for completeness only, "
                        "not counted as independent corroboration",
        "per_date_detail": detail_rows[:500],
        "admitted_records": 0,
    }
    (EV / "p190_chukul_cross_source_reconciliation_2026-12-01.json").write_text(
        json.dumps(out, indent=1, default=str) + "\n")
    with open(EV / "p190_chukul_cross_source_detail_2026-12-01.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(detail_rows[0]) if detail_rows
                           else ["date"])
        if detail_rows:
            w.writeheader()
            w.writerows(detail_rows)
    print(json.dumps(out["per_source_vs_chukul"], indent=1))


if __name__ == "__main__":
    main()
