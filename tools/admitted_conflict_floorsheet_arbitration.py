#!/usr/bin/env python3
"""Arbitrate admitted cross-source conflicts via floorsheet first/last prints.

For each admitted key where nepse_official and sharesansar_history disagree
(`admitted_cross_source_value_conflicts`), extract the symbol's floorsheet
contracts for that date from the pinned HF archive
(`data/staging/hf_floorsheet/<day>.csv.gz`) and compare:

- first print rate (by `time`)  -> open arbiter
- last print rate (by `time`)   -> close arbiter (advisory; official close
  is settlement-basis, tape last may differ legitimately)

Verdicts: OFFICIAL_CORROBORATED / ARCHIVE_CORROBORATED / NO_FLOORsheet_FILE /
TAPE_INCONCLUSIVE. Review-only; admitted_records=0.
"""
import csv
import gzip
import json
from collections import defaultdict
from pathlib import Path

STAMP = "2026-11-29"
ROOT = Path(".")
CONFLICTS = ROOT / f"evidence/admitted_cross_source_value_conflicts_{STAMP}.csv"
HF_DIR = ROOT / "data/staging/hf_floorsheet"
OUT_JSON = ROOT / f"evidence/admitted_conflict_floorsheet_arbitration_{STAMP}.json"
OUT_CSV = ROOT / f"evidence/admitted_conflict_floorsheet_arbitration_{STAMP}.csv"
TOL = 0.005


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _eq(a, b):
    return a is not None and b is not None and abs(a - b) <= TOL


def floorsheet_extremes(day, wanted):
    """Return {symbol: (first_rate, last_rate, n_contracts)} for one date."""
    path = HF_DIR / f"{day}.csv.gz"
    if not path.exists():
        return {}
    out = {}
    with gzip.open(path, "rt", encoding="utf-8-sig", errors="replace") as fh:
        for r in csv.DictReader(fh):
            sym = (r.get("stock_symbol") or "").strip().upper()
            if sym not in wanted:
                continue
            rate = _f(r.get("rate"))
            t = r.get("time") or ""
            if rate is None:
                continue
            cur = out.get(sym)
            if cur is None:
                out[sym] = [rate, rate, t, t, 1]
            else:
                cur[4] += 1
                if t < cur[2]:
                    cur[0], cur[2] = rate, t
                if t >= cur[3]:
                    cur[1], cur[3] = rate, t
    return {s: (v[0], v[1], v[4]) for s, v in out.items()}


def main():
    # group conflict keys by date
    by_day = defaultdict(set)
    keys = []
    with CONFLICTS.open(newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            sym = r["symbol"].strip().upper()
            day = r["trade_date"].strip()[:10]
            by_day[day].add(sym)
            keys.append((sym, day, r["values_json"]))

    tape = {}
    missing_days = []
    for day in sorted(by_day):
        res = floorsheet_extremes(day, by_day[day])
        if not res:
            missing_days.append(day)
        for sym, val in res.items():
            tape[(sym, day)] = val

    rows = []
    tally = defaultdict(int)
    for sym, day, vjson in keys:
        vals = {s["set"]: {k: _f(s.get(k)) for k in ("open", "high", "low", "close")}
                for s in json.loads(vjson)}
        off, ss = vals.get("nepse_official", {}), vals.get("sharesansar_history", {})
        ext = tape.get((sym, day))
        rec = {"symbol": sym, "trade_date": day,
               "official_open": off.get("open"), "ss_open": ss.get("open"),
               "official_close": off.get("close"), "ss_close": ss.get("close")}
        if ext is None:
            rec["verdict"] = "NO_FLOORsheet_FILE" if day in missing_days else "SYMBOL_NO_TRADES"
            tally[rec["verdict"]] += 1
        else:
            first, last, n = ext
            rec.update(first_rate=first, last_rate=last, contracts=n)
            # arbitrate whichever fields differ
            checks = []
            if not _eq(off.get("open"), ss.get("open")):
                checks.append(("open", first))
            if not _eq(off.get("close"), ss.get("close")):
                checks.append(("close", last))
            verdicts = []
            for field, tape_val in checks:
                ov = off.get(field)
                sv = ss.get(field)
                if _eq(tape_val, ov) and not _eq(tape_val, sv):
                    verdicts.append(f"{field}:OFFICIAL")
                elif _eq(tape_val, sv) and not _eq(tape_val, ov):
                    verdicts.append(f"{field}:ARCHIVE")
                elif _eq(tape_val, ov) and _eq(tape_val, sv):
                    verdicts.append(f"{field}:BOTH")
                else:
                    verdicts.append(f"{field}:TAPE_NEITHER")
            rec["field_verdicts"] = ";".join(verdicts)
            if any(v.endswith(":ARCHIVE") for v in verdicts):
                rec["verdict"] = "ARCHIVE_CORROBORATED"
            elif verdicts and all(v.endswith(":OFFICIAL") or v.endswith(":BOTH")
                                   for v in verdicts):
                rec["verdict"] = "OFFICIAL_CORROBORATED"
            else:
                rec["verdict"] = "TAPE_INCONCLUSIVE"
            tally[rec["verdict"]] += 1
        rows.append(rec)

    with OUT_CSV.open("w", newline="", encoding="utf-8") as fh:
        fields = ["symbol", "trade_date", "official_open", "ss_open",
                  "official_close", "ss_close", "first_rate", "last_rate",
                  "contracts", "field_verdicts", "verdict"]
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    result = {
        "kind": "admitted_conflict_floorsheet_arbitration",
        "stamp": STAMP,
        "conflict_keys": len(keys),
        "dates_needed": len(by_day),
        "floorsheet_files_present": len(by_day) - len(missing_days),
        "missing_floorsheet_dates": sorted(missing_days),
        "verdicts": dict(tally),
        "admitted_records_changed": 0,
        "note": "HF floorsheet first/last print used as transaction-tape "
                "arbiter for official-vs-archive conflicts on admitted "
                "Tier-A keys. Review-only.",
    }
    OUT_JSON.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
