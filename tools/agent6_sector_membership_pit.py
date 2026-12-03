#!/usr/bin/env python3
"""Agent-6 L4/T11: point-in-time sector membership consumer.

Builds effective-dated sector membership from transaction-level
evidence: the staged hf_floorsheet tapes carry a `sector` label on
every transaction, so (symbol, sector) observed on a trade date is
exchange-published membership evidence for that date — NOT inferred
from current classification.

For each (symbol, sector_id) we emit contiguous observed intervals:
  effective_from = first trade date observed with that sector
  effective_to   = last trade date observed (NULL => ongoing at
                   corpus end 2026-08-26)
Segments are split when a different sector is observed for the same
symbol (sector change) or when the symbol is absent (gap > 10
sessions => new segment; short gaps are bridged only if the same
sector resumes — suspension, not reclassification).

symbol -> security_id resolved via security_master.csv when
available; unresolved symbols keep security_id empty and are flagged.

Same-date sector conflicts (symbol trades under 2+ sector labels on
one date) are counted and the symbol-date is quarantined from
membership evidence (conservative).

Coverage: hf_floorsheet window 2024-01-02..2026-08-26 only.
Membership outside this window is UNVERIFIED and must block affected
sector aggregation. admitted_records=0.
"""
import csv
import gzip
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ARC = Path(__import__("os").environ.get("NEPSE_MASTER_DATA_ROOT", ROOT))
HF = ARC / "data/staging/hf_floorsheet"
EV = ROOT / "evidence"
STAMP = "2026-12-03"
OUT_CSV = EV / f"agent6_sector_membership_pit_{STAMP}.csv"
OUT_JSON = EV / f"agent6_sector_membership_pit_{STAMP}.json"

SECTOR_MAP = {
    "Commercial Banks": "Banking SubIndex",
    "Development Banks": "Development Bank Index",
    "Finance": "Finance Index",
    "Microfinance": "Microfinance Index",
    "Hotels And Tourism": "Hotels And Tourism Index",
    "Hydro Power": "HydroPower Index",
    "Investment": "Investment Index",
    "Life Insurance": "Life Insurance",
    "Manufacturing And Processing": "Manufacturing And Processing",
    "Mutual Fund": "Mutual Fund",
    "Non Life Insurance": "Non Life Insurance",
    "Others": "Others Index",
    "Tradings": "Trading Index",
}
UNMAPPED = {"", "Non-Convertible Debentures"}
GAP_BRIDGE_DAYS = 10  # calendar days; longer absence splits segment


def main():
    files = sorted(HF.glob("*.csv.gz"))
    # symbol -> {sector_id: sorted set of dates}; conflicts tracked
    obs = defaultdict(lambda: defaultdict(set))
    conflicts = defaultdict(set)   # symbol -> set of dates w/ 2+ sectors
    file_hashes = {}
    n_rows = 0
    for p in files:
        date = p.name[:10]
        h = hashlib.sha256()
        with p.open("rb") as fb:
            h.update(fb.read())
        file_hashes[date] = h.hexdigest()
        day_secs = defaultdict(set)
        with gzip.open(p, "rt") as f:
            for r in csv.DictReader(f):
                n_rows += 1
                sym = r["stock_symbol"]
                sec = r["sector"]
                if sec in UNMAPPED:
                    continue
                sid = SECTOR_MAP.get(sec)
                if sid is None:
                    continue
                day_secs[sym].add(sid)
        for sym, sids in day_secs.items():
            if len(sids) > 1:
                conflicts[sym].add(date)
                continue  # quarantined symbol-date
            sid = next(iter(sids))
            obs[sym][sid].add(date)

    # security_id map
    sm_path = ROOT / "security_master/security_master.csv"
    sid_map = {}
    if sm_path.exists():
        for r in csv.DictReader(open(sm_path)):
            sid_map[r["symbol"]] = r["security_id"]

    # build segments per (symbol, sector)
    all_dates = sorted({d for secs in obs.values()
                        for ds in secs.values() for d in ds})
    date_idx = {d: i for i, d in enumerate(all_dates)}
    import datetime as dt
    rows = []
    n_symbols = 0
    sector_changes = 0
    for sym, secs in sorted(obs.items()):
        n_symbols += 1
        # merge all sector observations into timeline
        timeline = []  # (date, sector_id)
        for sid, ds in secs.items():
            for d in ds:
                timeline.append((d, sid))
        timeline.sort()
        # contiguous segments of same sector allowing <=GAP days gaps
        seg_start = None
        seg_sec = None
        seg_last = None
        seg_dates = []
        def flush():
            nonlocal seg_start, seg_sec, seg_last, seg_dates
            if seg_sec is None:
                return
            rows.append({
                "security_id": sid_map.get(sym, ""),
                "symbol": sym, "sector_id": seg_sec,
                "effective_from": seg_start,
                "effective_to": seg_last,
                "n_observed_dates": len(seg_dates),
                "known_at": STAMP,
                "source": "hf_floorsheet_transactions",
                "source_sha256": ";".join(
                    sorted({file_hashes[d] for d in seg_dates})),
                "verification_status":
                    "OBSERVED_TRANSACTION_SECTOR" if sid_map.get(sym)
                    else "OBSERVED_TRANSACTION_SECTOR_NO_SECURITY_ID",
            })
        prev_date = None
        for d, sid in timeline:
            if seg_sec is None:
                seg_start, seg_sec, seg_last = d, sid, d
                seg_dates = [d]
            elif sid == seg_sec:
                gap = (dt.date.fromisoformat(d)
                       - dt.date.fromisoformat(seg_last)).days
                if gap <= GAP_BRIDGE_DAYS:
                    seg_last = d
                    seg_dates.append(d)
                else:
                    flush()
                    seg_start, seg_sec, seg_last = d, sid, d
                    seg_dates = [d]
            else:
                # sector change: close previous segment at prior obs
                flush()
                sector_changes += 1
                seg_start, seg_sec, seg_last = d, sid, d
                seg_dates = [d]
        flush()

    out = pd.DataFrame(rows)
    out.to_csv(OUT_CSV, index=False)

    # per-sector symbol coverage at corpus end
    latest = max(all_dates)
    end_membership = defaultdict(set)
    for r in rows:
        if r["effective_to"] == latest or \
                (r["effective_to"] and r["effective_to"] >= "2026-08-20"):
            end_membership[r["sector_id"]].add(r["symbol"])

    summary = {
        "artifact": "agent6_sector_membership_pit",
        "generated": STAMP, "admitted_records": 0,
        "method": "transaction-level sector labels from hf_floorsheet; "
                  "PIT intervals, no current-classification inference",
        "coverage_window": [min(all_dates), max(all_dates)],
        "floorsheet_files": len(files),
        "transaction_rows_scanned": n_rows,
        "symbols_with_membership": n_symbols,
        "sector_change_events": sector_changes,
        "same_date_sector_conflicts": {
            "symbols": len(conflicts),
            "symbol_dates": sum(len(v) for v in conflicts.values()),
        },
        "unmapped_sector_labels": sorted(UNMAPPED),
        "membership_rows": len(rows),
        "symbols_without_security_id": int(
            (out["security_id"] == "").sum()) if len(out) else 0,
        "sector_coverage_at_end": {
            k: len(v) for k, v in sorted(end_membership.items())},
        "known_at_semantics": "processing date; floorsheet staged corpus "
            "has no per-file retrieval timestamp — availability bounded "
            "by corpus window",
        "restrictions": [
            "Coverage limited to hf_floorsheet window "
            "2024-01-02..2026-08-26; earlier membership UNVERIFIED — "
            "blocks sector aggregation for those dates",
            "effective_to NULL-equivalent = last observed date; "
            "delisting inferred only by absence, not asserted",
            "Same-date multi-sector symbols quarantined",
            "Index membership (which symbols constitute each sector "
            "INDEX) is a separate methodology question — this table "
            "records floorsheet sector labels, not index "
            "constitution",
        ],
        "output_csv": OUT_CSV.name,
    }
    OUT_JSON.write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps({k: summary[k] for k in
                      ("coverage_window", "symbols_with_membership",
                       "sector_change_events", "membership_rows",
                       "same_date_sector_conflicts")}, indent=1))


if __name__ == "__main__":
    main()
