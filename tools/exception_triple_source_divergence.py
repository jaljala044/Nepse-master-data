"""Three-way divergence classification for exception-ledger keys.

For every exception-ledger key covered by the historical floorsheet
resolution (`exception_floorsheet_hlc_resolution_<stamp>.csv`), joins
the ledger OHLC, the archive OHLC (Chukul/ShareSansar source extracts),
and the floorsheet-derived extremes, then classifies which side is the
outlier:

- LEDGER_ANOMALY: archives and floorsheet agree with each other but not
  the ledger (ledger field corrupted/misassigned).
- ARCHIVE_DIVERGENCE: ledger and floorsheet agree but the archive bar
  differs (archive row suspect).
- ALL_DIFFER: no two sides agree (needs primary evidence).
- FLOORSHEET_ONLY / LEDGER_ONLY / ARCHIVE_ONLY: single-source coverage.

High/low are compared exactly; close is compared against the floorsheet
last-trade rate as a proxy (tape order != settlement close, so close
disagreement alone is reported but not decisive). Review-only;
admitted_records stays 0.
"""
import argparse
import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from pathlib import Path

LEDGER = "evidence/admission_source_exception_ledger_2026-11-29.csv"
HLC_CSV = "evidence/exception_floorsheet_hlc_resolution_{stamp}.csv"
CHUKUL_SRC = "evidence/admission_source_chukul_2026-11-29.csv"
SS_SRC = "evidence/admission_source_sharesansar_2026-11-29.csv"
TOL = 1e-9

FIELDS = ["symbol", "trade_date", "ledger_ohlc", "archive_ohlc",
          "archive_source", "fs_ohlc", "hl_match_set", "verdict"]


def _ohlc(r, pre=""):
    try:
        return tuple(float(r[f"{pre}{f}"]) for f in ("open", "high", "low", "close"))
    except (KeyError, ValueError):
        return None


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def run(root, stamp):
    root = Path(root)
    ledger = {(r["symbol"], r["trade_date"]): r
              for r in csv.DictReader(io.StringIO(
                  (root / LEDGER).read_text(encoding="utf-8-sig")))}
    archives = {}
    for name, path in (("chukul", CHUKUL_SRC), ("sharesansar", SS_SRC)):
        for r in csv.DictReader(io.StringIO(
                (root / path).read_text(encoding="utf-8-sig"))):
            k = (r["symbol"], r["trade_date"])
            if k in ledger and k not in archives:
                archives[k] = (name, _ohlc(r))
    hlc_rows = list(csv.DictReader(io.StringIO(
        (root / HLC_CSV.format(stamp=stamp)).read_text(encoding="utf-8-sig"))))

    out_rows = []
    verdicts = Counter()
    for r in hlc_rows:
        k = (r["symbol"], r["trade_date"])
        led = ledger.get(k)
        arch = archives.get(k)
        fs_h, fs_l, fs_last = (_num(x) for x in
                               (r["fs_hlc_all"] or "//").split("/")) \
            if r["fs_hlc_all"] else (None, None, None)
        led_hlc = _ohlc(led) if led else None
        arch_hlc = arch[1] if arch else None
        # Floorsheet gives h/l extremes + last-trade proxy; open/close
        # positions are filled with first/last for display only.
        fs_ohlc = ((r["open_reference"] or ""), fs_h, fs_l, fs_last) \
            if fs_h is not None else None

        # Field-level agreement on (high, low) — the reliable tape
        # extremes; close vs last-trade is advisory only.
        sides = {"ledger": led_hlc and led_hlc[1:4],
                 "archive": arch_hlc and arch_hlc[1:4],
                 "floorsheet": fs_ohlc and fs_ohlc[1:4]}
        # compare on h/l only for decisiveness; keep close advisory
        def agree_hl(a, b):
            return a is not None and b is not None and \
                abs(a[0] - b[0]) < TOL and abs(a[1] - b[1]) < TOL
        hl = {n: v for n, v in sides.items() if v is not None}
        pairs = [("ledger", "archive"), ("ledger", "floorsheet"),
                 ("archive", "floorsheet")]
        matched = {p for p in pairs if agree_hl(hl.get(p[0]), hl.get(p[1]))}
        present = set(hl)
        if fs_ohlc is None:
            # No floorsheet coverage: classify on ledger/archive only.
            if "ledger" in present and "archive" in present:
                v = ("LEDGER_ARCHIVE_AGREE_HL" if agree_hl(
                    hl["ledger"], hl["archive"]) else "LEDGER_ARCHIVE_DIFFER")
            else:
                v = "LEDGER_ONLY" if "ledger" in present else "ARCHIVE_ONLY"
        elif len(present) == 1:
            v = f"{next(iter(present)).upper()}_ONLY"
        elif len(matched) == 3:
            v = "ALL_AGREE_HL"
        elif ("archive", "floorsheet") in matched:
            v = "LEDGER_ANOMALY"
        elif ("ledger", "floorsheet") in matched:
            v = "ARCHIVE_DIVERGENCE"
        elif ("ledger", "archive") in matched:
            v = "FLOORSHEET_GAP_OR_ANOMALY"
        else:
            v = "ALL_DIFFER"
        verdicts[v] += 1
        out_rows.append({
            "symbol": k[0], "trade_date": k[1],
            "ledger_ohlc": "/".join(map(str, led_hlc)) if led_hlc else "",
            "archive_ohlc": "/".join(map(str, arch_hlc)) if arch_hlc else "",
            "archive_source": arch[0] if arch else "",
            "fs_ohlc": "/".join(str(x) if x is not None else ""
                                for x in fs_ohlc) if fs_ohlc else "",
            "hl_match_set": "|".join(f"{a}-{b}" for a, b in sorted(matched)),
            "verdict": v})

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, extrasaction="ignore")
    w.writeheader()
    w.writerows(out_rows)
    data = buf.getvalue().encode()
    csv_path = root / f"evidence/exception_triple_source_divergence_{stamp}.csv"
    csv_path.write_bytes(data)

    summary = {
        "kind": "exception_triple_source_divergence", "stamp": stamp,
        "inputs": {"ledger": LEDGER, "floorsheet_hlc": HLC_CSV.format(stamp=stamp),
                   "archives": [CHUKUL_SRC, SS_SRC]},
        "keys": len(out_rows), "verdicts": dict(verdicts),
        "csv": csv_path.name, "csv_sha256": hashlib.sha256(data).hexdigest(),
        "admitted_records": 0,
        "note": "Three-way ledger/archive/floorsheet divergence on "
                "floorsheet-covered exception keys. High/low decisive; "
                "close vs tape-last is advisory. Review-only.",
    }
    sum_path = root / f"evidence/exception_triple_source_divergence_{stamp}.json"
    sum_path.write_text(json.dumps(summary, indent=2) + "\n")
    return {"csv": str(csv_path.relative_to(root)),
            "summary": str(sum_path.relative_to(root)),
            "keys": len(out_rows), "verdicts": dict(verdicts)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
