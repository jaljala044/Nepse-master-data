#!/usr/bin/env python3
"""Third-source arbitration of admitted cross-source value conflicts.

For each of the 366 admitted keys where nepse_official and
sharesansar_history disagree (`admitted_cross_source_value_conflicts`),
join srijankarki07/nepse-data daily EOD (`data/staging/srijan_nepse_data/
daily/<y>/<d>.csv`) and zeuton (`data/staging/zeuton/nepse_prices.csv`)
as independent secondary witnesses per field.

Verdicts per key:
- OFFICIAL_WINS_n/n : official agrees with n secondary sources
- ARCHIVE_WINS      : a secondary source agrees with sharesansar against official
- NO_WITNESS        : no secondary coverage for the differing field

Review-only; admitted_records=0.
"""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

STAMP = "2026-11-29"
ROOT = Path(".")
CONFLICTS = ROOT / f"evidence/admitted_cross_source_value_conflicts_{STAMP}.csv"
SRIJAN_GLOB = "data/staging/srijan_nepse_data/daily/*/*.csv"
ZEUTON = ROOT / "data/staging/zeuton/nepse_prices.csv"
OUT_JSON = ROOT / f"evidence/admitted_conflict_third_source_arbitration_{STAMP}.json"
OUT_CSV = ROOT / f"evidence/admitted_conflict_third_source_arbitration_{STAMP}.csv"
TOL = 0.005


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _eq(a, b):
    return a is not None and b is not None and abs(a - b) <= TOL


def load_srijan():
    idx = {}
    for p in sorted(ROOT.glob(SRIJAN_GLOB)):
        day = p.stem
        with p.open(newline="", encoding="utf-8-sig", errors="replace") as fh:
            for r in csv.DictReader(fh):
                sym = (r.get("symbol") or "").strip().upper()
                if sym:
                    idx[(sym, day)] = {k: _f(r.get(k)) for k in
                                       ("open", "high", "low", "close", "volume")}
    return idx


def load_zeuton():
    idx = {}
    with ZEUTON.open(newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            sym = (r.get("symbol") or "").strip().upper()
            day = (r.get("date") or "").strip()[:10]
            if sym and day:
                idx[(sym, day)] = {k: _f(r.get(k)) for k in
                                   ("open", "high", "low", "close", "volume")}
    return idx


def main():
    srijan = load_srijan()
    zeuton = load_zeuton()
    out_rows = []
    tally = Counter()
    field_tally = defaultdict(Counter)

    with CONFLICTS.open(newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            sym = r["symbol"].strip().upper()
            day = r["trade_date"].strip()[:10]
            vals = json.loads(r["values_json"])
            src = {s["set"]: {k: _f(s.get(k)) for k in
                              ("open", "high", "low", "close", "volume")}
                   for s in vals}
            off, ss = src.get("nepse_official", {}), src.get("sharesansar_history", {})
            sr = srijan.get((sym, day), {})
            zt = zeuton.get((sym, day), {})
            witnesses = {"srijan": sr, "zeuton": zt}
            field_results = {}
            for field in ("open", "high", "low", "close", "volume"):
                ov, sv = off.get(field), ss.get(field)
                if ov is None or sv is None or _eq(ov, sv):
                    continue
                agree_off = sum(1 for w in witnesses.values()
                                if _eq(w.get(field), ov))
                agree_ss = sum(1 for w in witnesses.values()
                               if _eq(w.get(field), sv))
                covered = sum(1 for w in witnesses.values()
                              if w.get(field) is not None)
                if agree_off and not agree_ss:
                    v = "OFFICIAL_CORROBORATED"
                elif agree_ss and not agree_off:
                    v = "ARCHIVE_CORROBORATED_AGAINST_OFFICIAL"
                elif agree_off and agree_ss:
                    v = "BOTH_SIDES_CORROBORATED"
                elif covered == 0:
                    v = "NO_WITNESS"
                else:
                    v = "WITNESSES_NEITHER"
                field_results[field] = {
                    "official": ov, "sharesansar": sv,
                    "srijan": sr.get(field), "zeuton": zt.get(field),
                    "verdict": v,
                }
                field_tally[field][v] += 1
            if not field_results:
                continue
            key_verdicts = {f: fr["verdict"] for f, fr in field_results.items()}
            if all(v == "OFFICIAL_CORROBORATED" for v in key_verdicts.values()):
                kv = "OFFICIAL_WINS_ALL_FIELDS"
            elif any(v == "ARCHIVE_CORROBORATED_AGAINST_OFFICIAL"
                     for v in key_verdicts.values()):
                kv = "ARCHIVE_CHALLENGES_OFFICIAL"
            elif all(v == "NO_WITNESS" for v in key_verdicts.values()):
                kv = "NO_WITNESS"
            else:
                kv = "MIXED"
            tally[kv] += 1
            out_rows.append({
                "symbol": sym, "trade_date": day,
                "fields": ";".join(sorted(field_results)),
                "key_verdict": kv,
                "detail": json.dumps(field_results, sort_keys=True),
            })

    with OUT_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["symbol", "trade_date", "fields",
                                            "key_verdict", "detail"])
        w.writeheader()
        w.writerows(out_rows)

    result = {
        "kind": "admitted_conflict_third_source_arbitration",
        "stamp": STAMP,
        "conflict_keys": 366,
        "keys_with_differing_fields": len(out_rows),
        "key_verdicts": dict(tally),
        "field_verdicts": {k: dict(v) for k, v in field_tally.items()},
        "witness_sources": {"srijan_rows": len(srijan),
                            "zeuton_rows": len(zeuton)},
        "admitted_records_changed": 0,
        "note": "Review-only arbitration of admitted Tier-A cross-source "
                "conflicts using srijan + zeuton as secondary witnesses; "
                "does not alter admitted values.",
    }
    OUT_JSON.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
