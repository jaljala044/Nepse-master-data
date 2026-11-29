"""Arbitrate cross-source conflicts against the official NEPSE capture.

For each (symbol, date) in the Chukul-vs-ShareSansar mismatch CSV whose
date falls inside the pinned official `today-price` window
(2025-11-27→2026-11-27), compares both archives' OHLC against the
exchange's own open/high/low/close/volume. Verdicts:

- CHUKUL_MATCHES_OFFICIAL / SS_MATCHES_OFFICIAL — one archive reproduces
  the exchange bar exactly (field-level arbitration evidence).
- BOTH_MATCH_OFFICIAL — disagreement was numeric-format noise only.
- NEITHER_MATCHES_OFFICIAL — official bar differs from both archives.
- NO_OFFICIAL_ROW / RESPONSE_HASH_MISMATCH — fail-closed, unresolved.

Review-only: conflicts remain quarantined in the admission feeds; this
artifact prioritizes which side upstream should correct. admitted=0.
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

NPT = timezone(timedelta(hours=5, minutes=45))
SS_DIR = "data/staging/sharesansar_history"
CHUKUL_DIR = (Path(__file__).resolve().parent.parent.parent
              / "nepse-elite-ai-scanner-pro" / "data" / "evidence" / "raw"
              / "chukul" / "historydata" / "2026-11-29" / "symbols")

CONFLICTS = "evidence/cross_source_agreement_2026-11-29.csv"
CLASSIFICATION = "evidence/pr469_baseline/nepse_security_classification_parsed-classification.json"
HF_DIR = "data/staging/hf_floorsheet"
YONE_DIR = "data/staging/yonepse_floorsheet_tail"
YONE_GAPS_DIR = "data/staging/yonepse_floorsheet_gaps"
PV_DIR = (Path(__file__).resolve().parent.parent.parent
          / "nepse-elite-ai-scanner-pro" / "data" / "evidence" / "raw"
          / "nepse" / "price-volume-history" / "2026-11-29")
CAPTURE_REPORT = PV_DIR / "capture-report.json"
FIELDS = ["symbol", "trade_date", "chukul_ohlc", "ss_ohlc",
          "official_ohlc", "official_volume", "chukul_volume",
          "ss_volume", "fs_quantity", "volume_match", "volume_verdict",
          "verdict", "response_sha256",
          "fs_derived_ohlc", "fs_trades", "fs_favors"]


def _num(v):
    try:
        f = float(v)
        return int(f) if f == int(f) else f
    except (TypeError, ValueError):
        return None


def ohlc_tuple(o, h, l, c):
    return tuple(_num(x) for x in (o, h, l, c))


def fs_aggregate_hf(path):
    """symbol -> [first, max, min, last, trades, qty] preserving file order."""
    agg = {}
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            sym = (r.get("stock_symbol") or "").strip()
            rate = _num(r.get("rate"))
            qty = _num(r.get("quantity")) or 0
            if not sym or rate is None:
                continue
            a = agg.get(sym)
            if a is None:
                agg[sym] = [rate, rate, rate, rate, 1, qty]
            else:
                a[1] = max(a[1], rate)
                a[2] = min(a[2], rate)
                a[3] = rate
                a[4] += 1
                a[5] += qty
    return agg


def fs_aggregate_yone(path, id_to_symbol):
    doc = json.loads(path.read_text())
    agg = {}
    for t in doc.get("transactions", []):
        # [contractId, stockId, buyer, seller, qty, rate, amount, time]
        try:
            stock_id, qty, rate = int(t[1]), float(t[4]), float(t[5])
        except (TypeError, ValueError, IndexError):
            continue
        sym = id_to_symbol.get(stock_id)
        if not sym:
            continue
        qty = int(qty) if qty == int(qty) else qty
        rate = int(rate) if rate == int(rate) else rate
        a = agg.get(sym)
        if a is None:
            agg[sym] = [rate, rate, rate, rate, 1, qty]
        else:
            a[1] = max(a[1], rate)
            a[2] = min(a[2], rate)
            a[3] = rate
            a[4] += 1
            a[5] += qty
    return agg


def fs_day(root, day, id_to_symbol):
    hf = root / HF_DIR / f"{day}.csv.gz"
    if hf.is_file():
        try:
            return fs_aggregate_hf(hf)
        except (OSError, EOFError, csv.Error):
            return {}
    yp = root / YONE_DIR / f"{day}.json"
    if not yp.is_file():
        yp = root / YONE_GAPS_DIR / f"{day}.json"
    if yp.is_file():
        try:
            return fs_aggregate_yone(yp, id_to_symbol)
        except (OSError, ValueError):
            return {}
    return {}


def fs_verdict(ch, ss, fs_bar):
    """Count exact field matches of each archive vs the floorsheet bar.

    first/max/min/last are trade-print proxies: high/low are reliable,
    open/close are order-based approximations. A side must match strictly
    more fields to be favored; ties are inconclusive.
    """
    if fs_bar is None:
        return "FS_NO_DATA", "", "NO_DATA"
    ch_score = sum(1 for a, b in zip(ch, fs_bar) if a == b)
    ss_score = sum(1 for a, b in zip(ss, fs_bar) if a == b)
    derived = "/".join(str(x) for x in fs_bar[:4])
    if ch_score > ss_score:
        return f"FS_FAVORS_CHUKUL_{ch_score}v{ss_score}", derived, "CHUKUL"
    if ss_score > ch_score:
        return f"FS_FAVORS_SS_{ss_score}v{ch_score}", derived, "SS"
    return f"FS_TIE_{ch_score}v{ss_score}", derived, "TIE"


def source_volumes(root, needed):
    """(symbol, date) -> {'chukul': vol, 'ss': vol} from raw staged
    payloads (the agreement join reads these directly; candidate files
    are deduplicated and drop overlap-date Chukul rows)."""
    by_sym = {}
    for sym, day in needed:
        by_sym.setdefault(sym, set()).add(day)
    vols = {}
    for sym, days in by_sym.items():
        ch_path = CHUKUL_DIR / f"{sym}.json"
        if ch_path.is_file():
            try:
                doc = json.loads(ch_path.read_text())
            except (OSError, ValueError):
                doc = {}
            t, vol = doc.get("t", []), doc.get("vol", [])
            for i, ts in enumerate(t):
                d = datetime.fromtimestamp(float(ts), tz=NPT).date().isoformat()
                if d in days:
                    vols.setdefault((sym, d), {})["chukul"] = \
                        _num(vol[i]) if i < len(vol) else None
        ss_path = Path(root) / SS_DIR / f"{sym}.json"
        if ss_path.is_file():
            try:
                doc = json.loads(ss_path.read_text())
            except (OSError, ValueError):
                doc = {}
            cols = doc.get("cols", [])
            idx = {c: n for n, c in enumerate(cols)}
            if "vol" in idx and "d" in idx:
                vi, di = idx["vol"], idx["d"]
                for row in doc.get("rows", []):
                    d = row[di]
                    if d in days:
                        vols.setdefault((sym, d), {})["ss"] = _num(row[vi])
    return vols


def load_day(day, pinned):
    path = PV_DIR / f"{day}-response-body.bin"
    if not path.is_file():
        return None, None
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    if pinned.get(day) and sha != pinned[day]:
        return "HASH_MISMATCH", sha
    doc = json.loads(path.read_text())
    rows = {r.get("symbol"): r for r in doc.get("content", [])}
    return rows, sha


def run(root, stamp):
    root = Path(root)
    conflicts = list(csv.DictReader(
        io.StringIO((root / CONFLICTS).read_text(encoding="utf-8-sig"))))
    report = json.loads(CAPTURE_REPORT.read_text())
    pinned = {d["business_date"]: d["response_sha256"]
              for d in report.get("day_reports", [])}
    window = report.get("window", {})

    needed = sorted({r["trade_date"] for r in conflicts
                     if window.get("start", "") <= r["trade_date"] <= window.get("end", "")})
    day_cache = {d: load_day(d, pinned) for d in needed}

    out_rows = []
    verdicts = Counter()
    for r in conflicts:
        day, sym = r["trade_date"], r["symbol"]
        ch = ohlc_tuple(r["chukul_o"], r["chukul_h"], r["chukul_l"], r["chukul_c"])
        ss = ohlc_tuple(r["ss_o"], r["ss_h"], r["ss_l"], r["ss_c"])
        if day not in day_cache:
            verdicts["OUTSIDE_OFFICIAL_WINDOW"] += 1
            out_rows.append({"symbol": sym, "trade_date": day,
                             "chukul_ohlc": "/".join(map(str, ch)),
                             "ss_ohlc": "/".join(map(str, ss)),
                             "verdict": "OUTSIDE_OFFICIAL_WINDOW"})
            continue
        rows, sha = day_cache[day]
        if rows == "HASH_MISMATCH" or rows is None:
            verdicts["NO_OFFICIAL_ROW"] += 1
            out_rows.append({"symbol": sym, "trade_date": day,
                             "chukul_ohlc": "/".join(map(str, ch)),
                             "ss_ohlc": "/".join(map(str, ss)),
                             "verdict": "NO_OFFICIAL_ROW" if rows is None else "RESPONSE_HASH_MISMATCH",
                             "response_sha256": sha})
            continue
        off = rows.get(sym)
        if off is None:
            verdicts["NO_OFFICIAL_ROW"] += 1
            out_rows.append({"symbol": sym, "trade_date": day,
                             "chukul_ohlc": "/".join(map(str, ch)),
                             "ss_ohlc": "/".join(map(str, ss)),
                             "verdict": "NO_OFFICIAL_ROW",
                             "response_sha256": sha})
            continue
        official = ohlc_tuple(off.get("openPrice"), off.get("highPrice"),
                              off.get("lowPrice"), off.get("closePrice"))
        ov = _num(off.get("totalTradedQuantity"))
        ch_vol = next((_num(r[k]) for k in ("chukul_vol",) if k in r), None)
        ss_vol = next((_num(r[k]) for k in ("ss_vol",) if k in r), None)
        ch_match = ch == official
        ss_match = ss == official
        if ch_match and ss_match:
            v = "BOTH_MATCH_OFFICIAL"
        elif ch_match:
            v = "CHUKUL_MATCHES_OFFICIAL"
        elif ss_match:
            v = "SS_MATCHES_OFFICIAL"
        else:
            v = "NEITHER_MATCHES_OFFICIAL"
        verdicts[v] += 1
        out_rows.append({
            "symbol": sym, "trade_date": day,
            "chukul_ohlc": "/".join(map(str, ch)),
            "ss_ohlc": "/".join(map(str, ss)),
            "official_ohlc": "/".join(map(str, official)),
            "official_volume": ov, "chukul_volume": ch_vol, "ss_volume": ss_vol,
            "volume_match": (ch_vol == ov) if ch_vol is not None else "",
            "verdict": v, "response_sha256": sha,
        })

    # Second pass: for conflicts outside the official capture window,
    # arbitrate against pinned floorsheet days (HF csv.gz 2024-01..2026-08,
    # yonepse JSON tail 2026-08..2026-11).
    id_to_symbol = {r["id"]: r["symbol"]
                    for r in json.loads((root / CLASSIFICATION).read_text())}
    fs_cache = {}
    fs_days_loaded = 0
    for row in out_rows:
        if row["verdict"] != "OUTSIDE_OFFICIAL_WINDOW":
            continue
        day, sym = row["trade_date"], row["symbol"]
        if day not in fs_cache:
            fs_cache[day] = fs_day(root, day, id_to_symbol)
            fs_days_loaded += 1
        bar = fs_cache[day].get(sym)
        fs_bar = tuple(bar[:4]) if bar else None
        ch = tuple(float(x) for x in row["chukul_ohlc"].split("/"))
        ss = tuple(float(x) for x in row["ss_ohlc"].split("/"))
        verdict, derived, favors = fs_verdict(ch, ss, fs_bar)
        verdicts["OUTSIDE_OFFICIAL_WINDOW"] -= 1
        verdicts[verdict] += 1
        row.update({"verdict": verdict, "fs_derived_ohlc": derived,
                    "fs_trades": bar[4] if bar else "",
                    "fs_quantity": bar[5] if bar else "",
                    "fs_favors": favors})

    # Third pass: volume tie-break. Floorsheet quantity is an independent
    # third dimension; Chukul volume is known to equal floorsheet qty
    # exactly (reconciliation: 9,670/9,670), ShareSansar may differ.
    src_vol = source_volumes(
        root, {(r["symbol"], r["trade_date"]) for r in conflicts})
    vol_verdicts = Counter()
    for row in out_rows:
        vols = src_vol.get((row["symbol"], row["trade_date"])) or {}
        ch_v, ss_v = vols.get("chukul"), vols.get("ss")
        row["chukul_volume"] = ch_v if ch_v is not None else ""
        row["ss_volume"] = ss_v if ss_v is not None else ""
        ov = _num(row.get("official_volume"))
        if ov is not None and (ch_v is not None or ss_v is not None):
            ch_m = ch_v == ov if ch_v is not None else False
            ss_m = ss_v == ov if ss_v is not None else False
            row["volume_match"] = ("BOTH" if ch_m and ss_m else
                                   "CHUKUL" if ch_m else
                                   "SS" if ss_m else "NEITHER")
        fs_q = _num(row.get("fs_quantity"))
        if not row["verdict"].startswith("FS_TIE") or fs_q is None \
                or ch_v is None or ss_v is None:
            row["volume_verdict"] = ""
            continue
        ch_m, ss_m = ch_v == fs_q, ss_v == fs_q
        if ch_m and not ss_m:
            vv = "VOL_FAVORS_CHUKUL"
        elif ss_m and not ch_m:
            vv = "VOL_FAVORS_SS"
        elif ch_m and ss_m:
            vv = "VOL_BOTH_MATCH"
        else:
            vv = "VOL_NEITHER_MATCHES"
        row["volume_verdict"] = vv
        vol_verdicts[vv] += 1

    csv_path = root / f"evidence/conflict_official_resolution_{stamp}.csv"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, extrasaction="ignore")
    w.writeheader()
    w.writerows(out_rows)
    data = buf.getvalue().encode()
    csv_path.write_bytes(data)

    summary = {
        "kind": "conflict_official_resolution", "stamp": stamp,
        "conflicts": str(CONFLICTS), "conflict_rows": len(conflicts),
        "official_window": window, "days_loaded": len(day_cache),
        "floorsheet_days_loaded": fs_days_loaded,
        "volume_tiebreak": dict(vol_verdicts),
        "verdicts": dict(verdicts),
        "csv": csv_path.name, "csv_sha256": hashlib.sha256(data).hexdigest(),
        "admitted_records": 0,
        "note": "Review-only arbitration. Conflicts remain quarantined; "
                "verdicts prioritize which archive upstream should correct.",
    }
    sum_path = root / f"evidence/conflict_official_resolution_{stamp}.json"
    sum_path.write_text(json.dumps(summary, indent=2) + "\n")
    return {"csv": str(csv_path.relative_to(root)),
            "summary": str(sum_path.relative_to(root)),
            "conflicts": len(conflicts), "verdicts": dict(verdicts)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
