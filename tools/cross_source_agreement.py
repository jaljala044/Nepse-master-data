"""Quantify exact OHLC agreement between Chukul and ShareSansar history.

Both sources cover overlapping dates for the same symbols (ShareSansar
from 2024-03-04, Chukul full history). For every (symbol, date) present
in both, compares open/high/low/close exactly. This is the evidence
needed before `cross_source_keys` can be extended beyond exception keys:
only exact four-field agreement qualifies a history row for Tier B
cross-source validation; LTP-only or partial agreement does not.

Review-only: admitted=0, no record is promoted by this artifact.
"""
import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

SS_DIR = "data/staging/sharesansar_history"
CHUKUL_DIR = (Path(__file__).resolve().parent.parent.parent
              / "nepse-elite-ai-scanner-pro" / "data" / "evidence" / "raw"
              / "chukul" / "historydata" / "2026-11-29" / "symbols")
NPT = timezone(timedelta(hours=5, minutes=45))
FIELDS = ["symbol", "trade_date", "chukul_o", "chukul_h", "chukul_l",
          "chukul_c", "ss_o", "ss_h", "ss_l", "ss_c", "agreement"]
KEY_FIELDS = ["symbol", "date", "chukul_all_ohlc_match",
              "sharesansar_all_ohlc_match", "ledger_open", "ledger_high",
              "ledger_low", "ledger_close"]


def _num(v):
    try:
        f = float(v)
        return int(f) if f == int(f) else f
    except (TypeError, ValueError):
        return None


def ss_bars(path):
    doc = json.loads(path.read_text())
    cols = doc["cols"]
    idx = {c: n for n, c in enumerate(cols)}
    for row in doc["rows"]:
        yield (row[idx["d"]], _num(row[idx["o"]]), _num(row[idx["h"]]),
               _num(row[idx["l"]]), _num(row[idx["c"]]))


def chukul_bars(path):
    doc = json.loads(path.read_text())
    for i, ts in enumerate(doc["t"]):
        day = datetime.fromtimestamp(float(ts), tz=NPT).date().isoformat()
        yield (day, _num(doc["o"][i]), _num(doc["h"][i]),
               _num(doc["l"][i]), _num(doc["c"][i]))


def run(root, stamp):
    root = Path(root)
    stats = Counter()
    per_symbol = defaultdict(Counter)
    mismatches = []
    keys = []
    overlap_symbols = 0
    for ss_path in sorted((root / SS_DIR).glob("*.json")):
        symbol = ss_path.stem
        ch_path = CHUKUL_DIR / f"{symbol}.json"
        if not ch_path.is_file():
            stats["no_chukul_payload"] += 1
            continue
        ss_map = {}
        for d, o, h, l, c in ss_bars(ss_path):
            ss_map[d] = (o, h, l, c)
        overlap_symbols += 1
        for d, o, h, l, c in chukul_bars(ch_path):
            s = ss_map.get(d)
            if s is None:
                stats["chukul_only_date"] += 1
                continue
            exact = (o, h, l, c) == s
            stats["overlap_dates"] += 1
            per_symbol[symbol]["overlap"] += 1
            if exact:
                stats["exact_ohlc_match"] += 1
                per_symbol[symbol]["exact"] += 1
                keys.append({"symbol": symbol, "date": d,
                             "chukul_all_ohlc_match": "true",
                             "sharesansar_all_ohlc_match": "true",
                             "ledger_open": o, "ledger_high": h,
                             "ledger_low": l, "ledger_close": c})
            else:
                stats["ohlc_mismatch"] += 1
                per_symbol[symbol]["mismatch"] += 1
                mismatches.append({
                    "symbol": symbol, "trade_date": d,
                    "chukul_o": o, "chukul_h": h, "chukul_l": l, "chukul_c": c,
                    "ss_o": s[0], "ss_h": s[1], "ss_l": s[2], "ss_c": s[3],
                    "agreement": "MISMATCH",
                })

    csv_path = root / f"evidence/cross_source_agreement_{stamp}.csv"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS)
    w.writeheader()
    w.writerows(mismatches)
    data = buf.getvalue().encode()
    csv_path.write_bytes(data)

    keys_path = root / f"evidence/cross_source_history_keys_{stamp}.csv"
    kbuf = io.StringIO()
    kw = csv.DictWriter(kbuf, fieldnames=KEY_FIELDS)
    kw.writeheader()
    kw.writerows(keys)
    kdata = kbuf.getvalue().encode()
    keys_path.write_bytes(kdata)

    summary = {
        "kind": "cross_source_agreement", "stamp": stamp,
        "sources": {"sharesansar": "data/staging/sharesansar_history/*.json",
                    "chukul": str(CHUKUL_DIR)},
        "symbols_with_both": overlap_symbols,
        "stats": dict(stats),
        "per_symbol": {s: dict(c) for s, c in sorted(per_symbol.items())},
        "mismatch_csv": csv_path.name,
        "mismatch_csv_sha256": hashlib.sha256(data).hexdigest(),
        "history_keys_csv": keys_path.name,
        "history_keys_csv_sha256": hashlib.sha256(kdata).hexdigest(),
        "history_keys": len(keys),
        "admitted_records": 0,
        "note": "Review-only quantification. Exact four-field agreement is "
                "the bar for Tier B cross-source qualification; mismatches "
                "stay quarantined pending field-level review.",
    }
    sum_path = root / f"evidence/cross_source_agreement_{stamp}.json"
    sum_path.write_text(json.dumps(summary, indent=2) + "\n")
    return {"summary": str(sum_path.relative_to(root)),
            "mismatches": len(mismatches), "keys": len(keys),
            "stats": dict(stats)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
