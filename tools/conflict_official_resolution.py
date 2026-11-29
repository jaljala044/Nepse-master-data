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
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

CONFLICTS = "evidence/cross_source_agreement_2026-11-29.csv"
PV_DIR = (Path(__file__).resolve().parent.parent.parent
          / "nepse-elite-ai-scanner-pro" / "data" / "evidence" / "raw"
          / "nepse" / "price-volume-history" / "2026-11-29")
CAPTURE_REPORT = PV_DIR / "capture-report.json"
FIELDS = ["symbol", "trade_date", "chukul_ohlc", "ss_ohlc",
          "official_ohlc", "official_volume", "chukul_volume",
          "ss_volume", "volume_match", "verdict", "response_sha256"]


def _num(v):
    try:
        f = float(v)
        return int(f) if f == int(f) else f
    except (TypeError, ValueError):
        return None


def ohlc_tuple(o, h, l, c):
    return tuple(_num(x) for x in (o, h, l, c))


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
