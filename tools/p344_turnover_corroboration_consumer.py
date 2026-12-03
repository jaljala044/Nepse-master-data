#!/usr/bin/env python3
"""P344 — consumer-side verification of the Agent-8 turnover
corroboration CSV (p341_agent8_turnover_corroboration_2026-12-03.csv).

Executes the actual consumption checks a downstream consumer must pass:

  1. unique (symbol, trade_date) join keys — no duplicate observations
  2. every row verdict EXACT_AGREE with decimal-exact equality
  3. official_evidence_sha256 re-verified against stored raw payload
     bytes AND the payload's own turnover value for that symbol/date
  4. Agent-8 sidecar value equality (join back to
     canonical_record_turnover_v.csv)
  5. no fabricated values: every corroborated turnover exists in BOTH
     independent sources

Read-only; writes a verification JSON. admitted_records=0.
"""
import csv
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STG = Path("/Users/mac/Desktop/Nepse Elite V3.01/"
           "Nepse-master-data/data/staging/continuous_ingest")
if not (STG / "raw").exists():
    import os
    STG = Path(os.environ.get(
        "NEPSE_STAGING_ROOT",
        "/Users/mac/Desktop/Nepse Elite V3.01/"
        "Nepse-master-data/data/staging/continuous_ingest"))
A8 = Path("/Users/mac/Desktop/Nepse Elite V3.01/"
          "md-agent8-release/evidence")
CSV = ROOT / "evidence/p341_agent8_turnover_corroboration_2026-12-03.csv"


def D(x):
    try:
        v = Decimal(str(x))
        return v if v.is_finite() else None
    except Exception:
        return None


def main():
    rows = list(csv.DictReader(open(CSV)))
    problems = []
    keys = set()
    for i, r in enumerate(rows):
        k = (r["symbol"], r["trade_date"])
        if k in keys:
            problems.append({"row": i, "error": "duplicate_join_key",
                             "key": k})
        keys.add(k)
        if r["verdict"] != "EXACT_AGREE":
            problems.append({"row": i, "error": "non_agree_verdict"})
        if D(r["agent8_source_turnover"]) != D(r["official_turnover"]):
            problems.append({"row": i, "error": "decimal_mismatch"})

    # sidecar join-back
    sidecar = {}
    sp = A8 / "canonical_record_turnover_v.csv"
    if sp.exists():
        for r in csv.DictReader(open(sp)):
            sidecar[(r["symbol"], r["trade_date"])] = r["turnover"]
    sidecar_checked = sidecar_mismatch = 0
    for r in rows:
        v = sidecar.get((r["symbol"], r["trade_date"]))
        if v is None:
            problems.append({"key": [r["symbol"], r["trade_date"]],
                             "error": "missing_in_agent8_sidecar"})
        else:
            sidecar_checked += 1
            if D(v) != D(r["agent8_source_turnover"]):
                sidecar_mismatch += 1
                problems.append({"key": [r["symbol"], r["trade_date"]],
                                 "error": "sidecar_value_mismatch"})

    # official evidence hash + payload value re-verification
    cache = {}
    hash_checked = value_checked = 0
    for r in rows:
        day = r["trade_date"]
        if day not in cache:
            p = STG / "raw" / "nepse_official_today_price" / \
                f"{day}.json"
            if not p.exists():
                cache[day] = None
            else:
                body = p.read_bytes()
                cache[day] = (hashlib.sha256(body).hexdigest(),
                              json.loads(body).get("content") or [])
        ent = cache[day]
        if ent is None:
            problems.append({"key": [r["symbol"], day],
                             "error": "raw_payload_missing"})
            continue
        digest, content = ent
        hash_checked += 1
        if digest != r["official_evidence_sha256"]:
            problems.append({"key": [r["symbol"], day],
                             "error": "evidence_sha256_mismatch"})
            continue
        hit = [c for c in content
               if str(c.get("symbol", "")).upper() ==
               r["symbol"].upper()]
        if not hit:
            problems.append({"key": [r["symbol"], day],
                             "error": "symbol_not_in_payload"})
            continue
        value_checked += 1
        # official turnover field: totalTradedValue
        tv = D(hit[0].get("totalTradedValue"))
        if tv != D(r["official_turnover"]):
            problems.append({"key": [r["symbol"], day],
                             "error": "payload_turnover_mismatch"})

    out = {"artifact": "p344_turnover_corroboration_consumer_verify",
           "generated": "2026-12-03", "admitted_records": 0,
           "input_csv": CSV.name, "input_csv_sha256":
               hashlib.sha256(CSV.read_bytes()).hexdigest(),
           "rows": len(rows), "unique_keys": len(keys),
           "sidecar_join_checked": sidecar_checked,
           "sidecar_mismatches": sidecar_mismatch,
           "evidence_hash_checked": hash_checked,
           "payload_value_checked": value_checked,
           "problems": problems[:50], "problem_count": len(problems),
           "ok": not problems}
    Path("evidence/p344_turnover_consumer_verify_2026-12-03.json"
         ).write_text(json.dumps(out, indent=1))
    print(json.dumps({k: out[k] for k in
                      ("rows", "unique_keys", "sidecar_join_checked",
                       "evidence_hash_checked", "payload_value_checked",
                       "problem_count", "ok")}, indent=1))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
