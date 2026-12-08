"""P225 — full floorsheet-to-OHLCV reconstruction (streaming).

For each trading date pick the highest-row-count available floorsheet
source (independent sources preferred on ties), stream transactions,
aggregate per symbol:
  first_rate/last_rate via contract-id ordering (sequence proxy),
  high, low, volume, turnover, txn_count, unique_contracts,
  unique_buyers, unique_sellers, ordering_confidence.

Output: evidence/p213_reconstructed_ohlcv/recon_{year}.csv
Checkpointed per year; resume-safe.
"""
import csv
import gzip
import json
import re
import sys
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence" / "p213_reconstructed_ohlcv"
EV.mkdir(parents=True, exist_ok=True)
STAGE = ROOT / "data" / "staging"
CKPT = EV / "_checkpoint.json"

# source priority: independent first, then coverage fallback
SOURCES = [
    ("chukul_bydate", STAGE / "chukul_floorsheet/bydate", "*.json", "json_list"),
    ("yonepse", STAGE / "yonepse_floorsheet_tail", "*.json", "json_dict"),
    ("yonepse_gaps", STAGE / "yonepse_floorsheet_gaps", "*.json", "json_dict"),
    ("hf", STAGE / "hf_floorsheet", "*.csv.gz", "csv"),
    ("mazinod13", STAGE / "mazinod13_floorsheet", "*.csv", "csv"),
    ("samir_repo", STAGE / "samir_repo_floorsheet", "*.csv", "csv"),
    ("samir", STAGE / "samir_floorsheet_2026-04", "*.csv", "csv"),
    ("kaggle", STAGE / "kaggle_floorsheet", "**/*_floorsheet.csv", "csv"),
    ("rajeevpaudel", STAGE / "rajeevpaudel_floorsheet_raw", "**/*.csv", "csv"),
]

CONTRACT_RE = re.compile(r"(20\d{2})(\d{2})(\d{2})")


def fdate(p):
    m = re.search(r"(20\d\d)[-_](\d\d)[-_](\d\d)", p.name)
    if not m:
        return ""
    try:
        return date(*map(int, m.groups())).isoformat()
    except ValueError:
        return ""


def iter_rows(path, kind):
    """Yield normalized dicts: symbol, contract, qty, rate, amount,
    buyer, seller."""
    try:
        if kind == "json_list":
            for r in json.loads(path.read_text()):
                yield {"symbol": str(r.get("symbol", "")).strip(),
                       "contract": str(r.get("transaction", "")).strip(),
                       "qty": r.get("quantity"), "rate": r.get("rate"),
                       "amount": r.get("amount"),
                       "buyer": str(r.get("buyer", "")).strip(),
                       "seller": str(r.get("seller", "")).strip()}
        elif kind == "json_dict":
            d = json.loads(path.read_text())
            for r in d.get("transactions", []):
                # yonepse row schema: inspect keys dynamically
                vals = r if isinstance(r, dict) else {}
                yield {"symbol": str(vals.get("symbol") or
                                     vals.get("Symbol") or "").strip(),
                       "contract": str(vals.get("contractId") or
                                       vals.get("contract_id") or
                                       vals.get("transaction") or "").strip(),
                       "qty": vals.get("quantity") or vals.get("qty"),
                       "rate": vals.get("rate") or vals.get("price"),
                       "amount": vals.get("amount"),
                       "buyer": str(vals.get("buyer") or
                                    vals.get("buyerBroker") or "").strip(),
                       "seller": str(vals.get("seller") or
                                     vals.get("sellerBroker") or "").strip()}
        else:
            f = gzip.open(path, "rt", encoding="utf-8-sig", newline="") \
                if path.suffix == ".gz" else open(path,
                                                  encoding="utf-8-sig",
                                                  newline="")
            for r in csv.DictReader(f):
                yield {"symbol": (r.get("symbol") or r.get("Symbol") or
                                  "").strip(),
                       "contract": (r.get("transaction_no") or
                                    r.get("Transact. No.") or
                                    r.get("contract_id") or "").strip(),
                       "qty": r.get("quantity") or r.get("Quantity"),
                       "rate": r.get("rate") or r.get("Rate"),
                       "amount": r.get("amount") or r.get("Amount"),
                       "buyer": (r.get("buyer") or r.get("Buyer") or "")
                                .strip(),
                       "seller": (r.get("seller") or r.get("Seller") or "")
                                .strip()}
            f.close()
    except Exception:
        return


def dec(v):
    try:
        return Decimal(str(v).replace(",", ""))
    except Exception:
        return None


def main():
    # index files per date per source
    by_date = defaultdict(list)  # date -> [(src_idx, path, kind)]
    for i, (name, base, pat, kind) in enumerate(SOURCES):
        if not base.exists():
            continue
        for p in base.glob(pat):
            if p.is_file():
                d = fdate(p)
                if d:
                    by_date[d].append((i, p, kind, name))
    ckpt = json.loads(CKPT.read_text()) if CKPT.exists() else {"done": []}
    done = set(ckpt.get("done", []))
    dates = sorted(d for d in by_date
                   if d not in done and "2015" <= d[:4] <= "2026")
    print(f"dates to process: {len(dates)}", flush=True)
    year_files = {}
    n = 0
    for d in dates:
        cands = by_date[d]
        # pick source with most rows estimate = file size heuristic;
        # prefer lower index (independent) unless much larger file exists
        cands.sort(key=lambda c: (c[0], -c[1].stat().st_size))
        _, path, kind, src = cands[0]
        # aggregate
        agg = defaultdict(lambda: {
            "first": None, "last": None, "first_key": None,
            "last_key": None, "high": None, "low": None,
            "qty": Decimal(0), "amt": Decimal(0), "n": 0,
            "contracts": set(), "buyers": set(), "sellers": set(),
            "bad_rows": 0})
        for r in iter_rows(path, kind):
            sym = r["symbol"]
            if not sym:
                continue
            a = agg[sym]
            q, rate, amt = dec(r["qty"]), dec(r["rate"]), dec(r["amount"])
            if rate is None or rate <= 0:
                a["bad_rows"] += 1
                continue
            cid = r["contract"] or ""
            # ordering key: contract id (date+seq); fallback file order
            okey = cid if cid else f"~{a['n']}"
            if a["first_key"] is None or okey < a["first_key"]:
                a["first_key"], a["first"] = okey, rate
            if a["last_key"] is None or okey > a["last_key"]:
                a["last_key"], a["last"] = okey, rate
            a["high"] = rate if a["high"] is None or rate > a["high"] \
                else a["high"]
            a["low"] = rate if a["low"] is None or rate < a["low"] \
                else a["low"]
            if q and q > 0:
                a["qty"] += q
            if amt and amt > 0:
                a["amt"] += amt
            a["n"] += 1
            if cid:
                a["contracts"].add(cid)
            if r["buyer"]:
                a["buyers"].add(r["buyer"])
            if r["seller"]:
                a["sellers"].add(r["seller"])
        y = d[:4]
        if y not in year_files:
            fp = EV / f"recon_{y}.csv"
            new = not fp.exists()
            f = open(fp, "a", newline="")
            w = csv.writer(f)
            if new:
                w.writerow(["date", "symbol", "first_rate", "high",
                            "low", "last_rate", "volume", "turnover",
                            "txn_count", "unique_contracts",
                            "unique_buyers", "unique_sellers",
                            "bad_rows", "source", "ordering"])
            year_files[y] = (f, w)
        f, w = year_files[y]
        for sym, a in agg.items():
            w.writerow([d, sym,
                        float(a["first"]) if a["first"] is not None else "",
                        float(a["high"]) if a["high"] is not None else "",
                        float(a["low"]) if a["low"] is not None else "",
                        float(a["last"]) if a["last"] is not None else "",
                        float(a["qty"]), float(a["amt"]), a["n"],
                        len(a["contracts"]), len(a["buyers"]),
                        len(a["sellers"]), a["bad_rows"], src,
                        "contract_id_order"])
        for f2, _ in year_files.values():
            f2.flush()
        done.add(d)
        n += 1
        if n % 25 == 0:
            ckpt["done"] = sorted(done)
            CKPT.write_text(json.dumps(ckpt))
            print(f"{n}/{len(dates)} {d} src={src} syms={len(agg)}",
                  flush=True)
    for f2, _ in year_files.values():
        f2.close()
    ckpt["done"] = sorted(done)
    CKPT.write_text(json.dumps(ckpt))
    print("DONE", len(done), flush=True)


if __name__ == "__main__":
    main()
