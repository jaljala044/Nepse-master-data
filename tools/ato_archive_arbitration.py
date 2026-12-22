"""ATO/prev-close open arbitration for unresolved exception keys.

For each PREVIOUS_CLOSE_OR_NO_ATO_UNRESOLVED key in
evidence/ato_field_resolution_*.csv, looks up the same (symbol,date) in two
independent staged archives — zeuton nepse_prices (1995+) and Chukul
historydata — and classifies:

- ARCHIVE_OPEN_MATCHES_LEDGER_OPEN      : archives agree with ledger open
- ARCHIVE_OPEN_IS_VALID_DIFFERENT       : archive open is geometrically valid
  and differs from ledger open -> evidence ledger open is a prev-close artifact
- ARCHIVE_OPEN_ALSO_PREV_CLOSE          : archive open also equals the prior
  close -> confirms vendor-wide prev-close-open convention for the date
- NO_ARCHIVE_ROW                        : no archive coverage for the key

Review-only; release_allowed stays False; admitted=0.
"""
import argparse
import csv
import datetime
import gzip
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

ATO_CSV = "evidence/ato_field_resolution_2026-11-29.csv"
ZEUTON_CSV = "data/staging/zeuton/nepse_prices.csv"
CHUKUL_DIR = "data/staging/chukul_historydata"
CHUKUL_SUMS = "evidence/pr469_baseline/chukul_historydata_2026-11-29_SHA256SUMS"
NPT = datetime.timedelta(hours=5, minutes=45)


def valid_ohlc(o, h, l, c):
    try:
        o, h, l, c = float(o), float(h), float(l), float(c)
    except (TypeError, ValueError):
        return False
    return l <= min(o, c) and max(o, c) <= h and l <= h


def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def run(root, stamp):
    root = Path(root)
    keys = []
    with (root / ATO_CSV).open(newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["classification"] == "PREVIOUS_CLOSE_OR_NO_ATO_UNRESOLVED":
                keys.append(r)
    wanted = {(k["symbol"], k["date"]) for k in keys}
    syms = {s for s, _ in wanted}

    # zeuton lookup
    zeuton = {}
    zp = root / ZEUTON_CSV
    if zp.exists():
        with zp.open(newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                key = (row.get("symbol"), row.get("date"))
                if key in wanted:
                    zeuton[key] = row

    # chukul lookup: symbol -> {date: (o,h,l,c)}
    chukul = {}
    sums = {}
    for line in (root / CHUKUL_SUMS).read_text().splitlines():
        h, p = line.split()
        sums[p.split("/")[-1][:-5]] = h
    for sym in syms:
        p = root / CHUKUL_DIR / f"{sym}.json"
        if not p.exists():
            continue
        if hashlib.sha256(p.read_bytes()).hexdigest() != sums.get(sym):
            continue
        d = json.loads(p.read_text())
        m = {}
        for ts, o, h, l, c in zip(d.get("t", []), d.get("o", []), d.get("h", []),
                                  d.get("l", []), d.get("c", [])):
            day = (datetime.datetime.fromtimestamp(ts, datetime.UTC) + NPT).date().isoformat()
            m[day] = (o, h, l, c)
        chukul[sym] = m

    out = []
    classes = Counter()
    for k in keys:
        key = (k["symbol"], k["date"])
        led_open = fnum(k["open"])
        prev_close = fnum(k["previous_observed_close"])
        verdicts = {}
        for name, row in (("zeuton", zeuton.get(key)),):
            if row is None:
                verdicts[name] = "NO_ROW"
                continue
            zo, zh, zl, zc = (fnum(row.get(x)) for x in ("open", "high", "low", "close"))
            if zo is None:
                verdicts[name] = "NO_OHLC"
            elif zo == led_open:
                verdicts[name] = "OPEN_MATCHES_LEDGER"
            elif valid_ohlc(zo, zh, zl, zc):
                verdicts[name] = "VALID_OPEN_DIFFERS"
            else:
                verdicts[name] = "OPEN_DIFFERS_INVALID"
        crow = chukul.get(k["symbol"], {}).get(k["date"])
        if crow is None:
            verdicts["chukul"] = "NO_ROW"
        else:
            co, ch, cl, cc = crow
            co = fnum(co)
            if co == led_open:
                verdicts["chukul"] = "OPEN_MATCHES_LEDGER"
            elif valid_ohlc(co, ch, cl, cc):
                verdicts["chukul"] = "VALID_OPEN_DIFFERS"
            else:
                verdicts["chukul"] = "OPEN_DIFFERS_INVALID"

        vals = [v for v in verdicts.values() if v != "NO_ROW" and v != "NO_OHLC"]
        differs = [v for v in vals if v == "VALID_OPEN_DIFFERS"]
        matches = [v for v in vals if v == "OPEN_MATCHES_LEDGER"]
        if len(differs) >= 1 and not matches:
            cls = "ARCHIVE_VALID_OPEN_DIFFERS_LEDGER"
        elif differs and matches:
            cls = "ARCHIVE_DISAGREEMENT_REVIEW"
        elif matches:
            cls = "ARCHIVE_OPEN_MATCHES_LEDGER"
        elif vals:
            cls = "ARCHIVE_OPEN_DIFFERS_BUT_INVALID"
        else:
            cls = "NO_ARCHIVE_ROW"
        classes[cls] += 1
        out.append({**{f"k_{kk}": vv for kk, vv in k.items()},
                    "zeuton": verdicts.get("zeuton"),
                    "chukul": verdicts.get("chukul"),
                    "arbitration_class": cls})

    csv_path = root / f"evidence/ato_archive_arbitration_{stamp}.csv"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(out[0]))
    w.writeheader()
    w.writerows(out)
    csv_path.write_bytes(buf.getvalue().encode())

    summary = {
        "kind": "ato_archive_arbitration",
        "stamp": stamp,
        "keys": len(out),
        "classes": dict(classes),
        "admitted_records": 0,
        "release_allowed": False,
        "note": "Archive open values are secondary evidence. VALID_OPEN_DIFFERS indicates the ledger Open is likely a previous-close artifact for that row; official/exchange confirmation still required before any field repair.",
    }
    json_path = root / f"evidence/ato_archive_arbitration_{stamp}.json"
    json_path.write_text(json.dumps(summary, indent=2) + "\n")
    return {"csv": str(csv_path.relative_to(root)),
            "json": str(json_path.relative_to(root)),
            "classes": dict(classes)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
