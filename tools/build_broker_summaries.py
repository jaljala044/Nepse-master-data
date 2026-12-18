"""Build broker buy/sell summaries from staged floorsheet sources.

Spec §6.3 / P9.1–P9.3. One authoritative floorsheet source per trading
date (priority order below) so transactions are never double-counted:

  1. mazinod13_floorsheet   (official API CSV, 2026-09+)
  2. yonepse_floorsheet_*   (official API JSON, 2026-08-27+ and HF gap-fill)
  3. hf_floorsheet          (validated HF CSV.gz, 2024-01→2026-08)
  4. kaggle_floorsheet      (2014-05→2026-04 archive)
  5. samir_floorsheet       (Apr 2026 supplement)

Per (symbol, broker, date): buy/sell quantity+amount+trade counts,
net quantity/amount, average buy/sell price, accumulation/distribution
scores, broker concentration. Transaction-based net flow only — never
beneficial ownership. Broker numbers are exchange member ids.

Outputs (verified/broker/):
  daily/broker_daily_YYYY.csv      — partitioned by year
  broker_weekly_summary.csv        — ISO year-week
  broker_monthly_summary.csv       — YYYY-MM
"""
import argparse
import csv
import gzip
import json
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from history_boundary import record_in_window, EXCLUDED_LABEL

ROOT = Path(__file__).resolve().parent.parent
STG = ROOT / "data/staging"
CLASSIFICATION = (ROOT / "evidence/pr469_baseline"
                  / "nepse_security_classification_parsed-classification.json")


def _num(v):
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def iso_week(d):
    y, w, _ = date.fromisoformat(d).isocalendar()
    return f"{y}-W{w:02d}"


def emit(acc, outdir):
    daily_dir = outdir / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    by_year = defaultdict(list)
    for (sym, broker, d), a in acc.items():
        by_year[d[:4]].append((sym, broker, d, a))
    day_files = {}
    for year, rows in by_year.items():
        p = daily_dir / f"broker_daily_{year}.csv"
        with p.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["symbol", "broker_number", "date", "buy_quantity",
                        "sell_quantity", "net_quantity", "buy_amount",
                        "sell_amount", "net_amount", "average_buy_price",
                        "average_sell_price", "buy_trade_count",
                        "sell_trade_count", "accumulation_score",
                        "distribution_score", "broker_concentration",
                        "verification_status"])
            for sym, broker, d, a in sorted(rows):
                bq, bamt, bt, sq, samt, st = a
                nq, namt = bq - sq, bamt - samt
                abp = round(bamt / bq, 4) if bq else ""
                asp = round(samt / sq, 4) if sq else ""
                tot_q = bq + sq
                conc = round(max(bq, sq) / tot_q, 4) if tot_q else ""
                acc_score = round(nq / tot_q, 4) if tot_q else ""
                w.writerow([sym, broker, d, bq, sq, nq, bamt, samt, namt,
                            abp, asp, bt, st, acc_score,
                            round(-acc_score, 4) if acc_score != "" else "",
                            conc, "UNVERIFIED_SOURCE_ONLY"])
        day_files[year] = p

    wk = defaultdict(lambda: [0.0] * 6)
    mo = defaultdict(lambda: [0.0] * 6)
    for (sym, broker, d), a in acc.items():
        for key, store in ((iso_week(d), wk), (d[:7], mo)):
            v = store[(sym, broker, key)]
            for i, x in enumerate(a):
                v[i] += x
    for name, store, pcol in (("broker_weekly_summary.csv", wk, "iso_week"),
                              ("broker_monthly_summary.csv", mo, "month")):
        with (outdir / name).open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["symbol", "broker_number", pcol,
                        "buy_quantity", "sell_quantity", "net_quantity",
                        "buy_amount", "sell_amount", "net_amount",
                        "average_buy_price", "average_sell_price",
                        "buy_trade_count", "sell_trade_count",
                        "verification_status"])
            for (sym, broker, per), v in sorted(store.items()):
                bq, bamt, bt, sq, samt, st = v
                w.writerow([sym, broker, per, bq, sq, bq - sq, bamt, samt,
                            bamt - samt,
                            round(bamt / bq, 4) if bq else "",
                            round(samt / sq, 4) if sq else "",
                            int(bt), int(st), "UNVERIFIED_SOURCE_ONLY"])
    return day_files


def add_tx(acc, sym, broker_b, broker_s, qty, rate, amount, d):
    qty = _num(qty)
    rate = _num(rate)
    amt = _num(amount)
    if qty is None:
        return
    if amt is None:
        amt = (qty or 0.0) * (rate or 0.0)
    for broker, side in ((broker_b, 0), (broker_s, 3)):
        if broker in (None, "", "0"):
            continue
        k = (sym, str(broker).strip(), d)
        a = acc.get(k)
        if a is None:
            a = acc[k] = [0.0, 0.0, 0, 0.0, 0.0, 0]
        if side == 0:
            a[0] += qty; a[1] += amt; a[2] += 1
        else:
            a[3] += qty; a[4] += amt; a[5] += 1


def load_id_map(root):
    m = {}
    try:
        for r in json.loads(CLASSIFICATION.read_text()):
            m[str(r["id"])] = r["symbol"]
    except (OSError, ValueError, KeyError):
        pass
    return m


def iter_file(path, src, id_map, d):
    """Yield (sym, buyer, seller, qty, rate, amount) for one floorsheet file."""
    try:
        if src == "kaggle":
            with path.open(newline="", encoding="utf-8-sig") as f:
                for row in csv.DictReader(f):
                    yield (row.get("Symbol", "").strip(), row.get("Buyer"),
                           row.get("Seller"), row.get("Quantity"),
                           row.get("Rate"), row.get("Amount"))
        elif src == "hf":
            # T22-CONFLICT quarantine: rows whose normalized contract id
            # matches a chukul transaction with different content are
            # excluded from broker accumulation/distribution.
            try:
                sys.path.insert(0, str(Path(__file__).resolve().parent))
                import t13_strict_timestamp as _T13
                _cq = _T13.conflict_cids(d)
            except Exception:
                _cq = set()
            with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    cid = str(row.get("contract_no") or "").strip("'\"").strip()
                    if cid and cid in _cq:
                        continue
                    yield (row.get("stock_symbol", "").strip(), row.get("buyer"),
                           row.get("seller"), row.get("quantity"),
                           row.get("rate"), row.get("amount"))
        elif src == "yonepse":
            doc = json.loads(path.read_text())
            for t in doc.get("transactions", []):
                try:
                    sid, buyer, seller = int(t[1]), t[2], t[3]
                    qty, rate, amt = t[4], t[5], t[6]
                except (TypeError, ValueError, IndexError):
                    continue
                yield (id_map.get(str(sid), f"ID{sid}"), buyer, seller,
                       qty, rate, amt)
        elif src == "mazinod13":
            with path.open(newline="", encoding="utf-8-sig") as f:
                for row in csv.DictReader(f):
                    yield (row.get("stockSymbol", "").strip(),
                           row.get("buyerMemberId"), row.get("sellerMemberId"),
                           row.get("contractQuantity"), row.get("contractRate"),
                           row.get("contractAmount"))
        elif src == "samir":
            with path.open(newline="", encoding="utf-8-sig") as f:
                for row in csv.DictReader(f):
                    yield (row.get("stock_symbol", "").strip(), row.get("buyer"),
                           row.get("seller"), row.get("quantity"),
                           row.get("rate"), row.get("amount"))
    except (OSError, EOFError, ValueError, csv.Error):
        return


def collect_files(root):
    """date -> (src, path) applying priority: mazinod13 > yonepse > hf > kaggle > samir."""
    found = {}
    def put(d, src, p):
        if d and (d not in found or _PRI[src] < _PRI[found[d][0]]):
            found[d] = (src, p)
    PRI = {"mazinod13": 0, "yonepse": 1, "hf": 2, "kaggle": 3, "samir": 4}
    global _PRI
    _PRI = PRI
    for p in (root / "data/staging/mazinod13_floorsheet").glob("*.csv"):
        put(p.stem, "mazinod13", p)
    for sub in ("yonepse_floorsheet_tail", "yonepse_floorsheet_gaps"):
        for p in (root / "data/staging" / sub).glob("*.json"):
            put(p.stem, "yonepse", p)
    for p in (root / "data/staging/hf_floorsheet").glob("*.csv.gz"):
        put(p.name[:10], "hf", p)
    for p in (root / "data/staging/kaggle_floorsheet/NEPSE_data").glob("*/*.csv"):
        put(p.stem[:10].replace("_", "-"), "kaggle", p)
    for p in (root / "data/staging/samir_floorsheet_2026-04").glob("*.csv"):
        put(p.stem[-10:], "samir", p)
    return found


def run(root, outdir, only_year=None):
    root = Path(root)
    outdir = Path(outdir)
    id_map = load_id_map(root)
    files = collect_files(root)
    n_excluded_dates = sum(1 for d in files if record_in_window(d))
    files = {d: sp for d, sp in files.items() if not record_in_window(d)}
    if only_year:
        files = {d: sp for d, sp in files.items() if d.startswith(only_year)}
    acc = {}
    per_source = defaultdict(int)
    for d in sorted(files):
        src, path = files[d]
        n = 0
        for sym, b, s, q, r, a in iter_file(path, src, id_map, d):
            add_tx(acc, sym, b, s, q, r, a, d)
            n += 1
        per_source[src] += n
        if n == 0:
            print(f"WARN empty {src} file for {d}", file=sys.stderr)
    day_files = emit(acc, outdir)
    return {"dates": len(files), "sources": dict(per_source),
            "excluded_pre_2015_dates": n_excluded_dates,
            "excluded_label": EXCLUDED_LABEL,
            "symbol_broker_date_keys": len(acc),
            "daily_files": {k: str(v) for k, v in day_files.items()},
            "verification_status": "UNVERIFIED_SOURCE_ONLY"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--outdir", type=Path, default=ROOT / "verified/broker")
    p.add_argument("--year", default=None)
    a = p.parse_args()
    print(json.dumps(run(a.root, a.outdir, a.year), indent=2))


if __name__ == "__main__":
    main()
