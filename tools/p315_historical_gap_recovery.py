"""P315: historical OHLCV gap recovery candidates — 2017 onward.

Scope: VERIFIED_OPEN/EXCEPTIONAL_OPEN sessions from 2017-01-01 onward
with zero bars in verified/ohlcv/daily (P157 coverage register). All
153 sessions are already covered by staged secondary sources; this
tool inventories the gap, builds source-bound recovery CANDIDATES via
the P312 independent-lineage consensus rule, validates them, and emits
a coverage report. Review-only: nothing is admitted.

Lineage groups (P312-documented acquisition paths, not labels):
  G_SRIJAN = srijan_nepse_data + zeuton + ibliss (one lineage)
  G_CHUKUL = chukul_historydata + ten_year rows routed chukul_*
  G_FS     = p213 floorsheet reconstruction (transaction tape; votes
             ONLY order-independent fields H/L/V/T — never O/C)
  sharesansar = Tier-D corroboration only, never votes.

Consensus: a field is CANDIDATE_CONSENSUS only when >=2 independent
groups agree on the exact Decimal value. Record candidate requires
open+high+low+close+volume consensus; turnover reported separately
(canonical verified schema carries no turnover column).

Outputs (evidence/, stamp 2026-12-01):
  p315_missing_session_inventory_2026-12-01.{json,csv}
  p315_source_coverage_matrix_2026-12-01.csv
  p315_recovery_candidates_2026-12-01.{json,csv}
  p315_acquisition_report_2026-12-01.json
"""
import csv, json, hashlib, sys
from decimal import Decimal
from pathlib import Path
from collections import Counter, defaultdict

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
sys.path.insert(0, str(ROOT / "tools"))
import p312_correction_integrity as p312  # noqa: E402

STAMP = "2026-12-01"
ARC = Path("/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data")
STG = ARC / "data/staging"
COVERAGE = EV / "p157_ohlcv_coverage_2026-12-01.json"
RECON = EV / "p213_reconstructed_ohlcv_v2"
SCOPE_START = "2017-01-01"
FIELDS = ["open", "high", "low", "close", "volume", "turnover"]
CANDLE_FIELDS = ["open", "high", "low", "close", "volume"]

SRIJAN_DIR = STG / "srijan_nepse_data/daily"
CHUKUL_DIR = STG / "chukul_ohlcv_2015_2026"
ZEUTON = STG / "zeuton/nepse_prices.csv"
TEN_YEAR = STG / "ten_year_ohlcv"
IBLISS = STG / "ibliss/data"
SHAREHUB = STG / "sharehub_ltp_cache"
SHARESAN = STG / "sharesansar_ohlcv_2015_2026"


def dec(x):
    return p312.dec(x)


def canon(d):
    return p312.canon(d) if d is not None else None


def missing_sessions():
    d = json.loads(COVERAGE.read_text())
    return sorted(x for x in d["sessions_missing_all_bars"]
                  if x >= SCOPE_START)


# ---------- loaders ----------

def load_srijan(dates):
    out = {}
    for d in dates:
        p = SRIJAN_DIR / d[:4] / f"{d}.csv"
        if not p.exists():
            continue
        for r in csv.DictReader(open(p, newline="")):
            s = r["symbol"]
            rec = {f: dec(r.get(f)) for f in
                   ("open", "high", "low", "close", "volume", "turnover")}
            _put(out, (d, s), {"group": "G_SRIJAN", "fields": rec,
                               "artifact": str(p.relative_to(ARC)),
                               "source": "srijan_nepse_data"}, p.name)
    return out


def load_chukul(dates):
    out = {}
    years = sorted({d[:4] for d in dates})
    for y in years:
        p = CHUKUL_DIR / f"chukul_ohlcv_{y}.csv"
        if not p.exists():
            continue
        want = {d for d in dates if d[:4] == y}
        for r in csv.DictReader(open(p, newline="")):
            d = r["trade_date"]
            if d not in want:
                continue
            rec = {"open": dec(r["open"]), "high": dec(r["high"]),
                   "low": dec(r["low"]), "close": dec(r["close"]),
                   "volume": dec(r["volume"]),
                   "turnover": dec(r.get("amount")) or dec(r.get("turnover"))}
            _put(out, (d, r["symbol"]),
                 {"group": "G_CHUKUL", "fields": rec,
                  "artifact": str(p.relative_to(ARC)),
                  "source": "chukul_historydata"}, p.name)
    return out


def load_zeuton(pairs):
    out = {}
    if not ZEUTON.exists():
        return out
    for r in csv.DictReader(open(ZEUTON, newline="")):
        k = (r["date"], r["symbol"])
        if k not in pairs:
            continue
        rec = {f: dec(r.get(f)) for f in
               ("open", "high", "low", "close", "volume", "turnover")}
        _put(out, k, {"group": "G_SRIJAN", "fields": rec,
                      "artifact": str(ZEUTON.relative_to(ARC)),
                      "source": "zeuton_nepse_prices(srijan_lineage)"},
             ZEUTON.name)
    return out


def load_ten_year(dates, pairs):
    out = {}
    for y in sorted({d[:4] for d in dates}):
        p = TEN_YEAR / f"ten_year_{y}.csv"
        if not p.exists():
            continue
        for r in csv.DictReader(open(p, newline="")):
            k = (r["trade_date"], r["symbol"])
            if k not in pairs:
                continue
            ps = r.get("primary_source", "")
            grp = ("G_CHUKUL" if "chukul" in ps
                   else "G_SRIJAN" if "srijan" in ps else None)
            if grp is None:
                continue
            rec = {f: dec(r.get(f)) for f in
                   ("open", "high", "low", "close", "volume", "turnover")}
            # ten_year carries adj_* columns — raw cols only, basis raw
            _put(out, k, {"group": grp, "fields": rec,
                          "artifact": str(p.relative_to(ARC)),
                          "source": f"ten_year_ohlcv({ps})"}, p.name)
    return out


def load_ibliss(pairs):
    out = {}
    for p in sorted(IBLISS.glob("*.csv")):
        s = p.stem
        try:
            for r in csv.DictReader(open(p, newline="")):
                k = (r.get("published_date") or r.get("date"), s)
                if k not in pairs:
                    continue
                rec = {"open": dec(r.get("open")),
                       "high": dec(r.get("high")),
                       "low": dec(r.get("low")),
                       "close": dec(r.get("close")),
                       "volume": dec(r.get("traded_quantity")),
                       "turnover": dec(r.get("traded_amount"))}
                _put(out, k, {"group": "G_SRIJAN", "fields": rec,
                              "artifact": str(p.relative_to(ARC)),
                              "source": "ibliss_nepse_data(srijan_lineage)"},
                     p.name)
        except Exception:
            continue
    return out


def load_floorsheet(dates):
    """G_FS votes: H/L/V/T only (order-independent). O/C never vote."""
    out = {}
    for d in dates:
        p = RECON / f"{d}.csv"
        if not p.exists():
            continue
        for r in csv.DictReader(open(p, newline="")):
            s = r["symbol"]
            rec = {"high": dec(r["high"]), "low": dec(r["low"]),
                   "volume": dec(r["volume"]),
                   "turnover": dec(r["turnover"]),
                   "open_tape": dec(r["first_rate"]),
                   "close_tape": dec(r["last_rate"]),
                   "txn_count": dec(r["txn_count"])}
            _put(out, (d, s),
                 {"group": "G_FS", "fields": rec,
                  "artifact": str(p.relative_to(ROOT)),
                  "source": "p213_reconstructed_ohlcv_v2"}, p.name)
    return out


def _put(store, key, value, source):
    if key in store:
        if store[key] != value:
            raise ValueError(f"{source}:conflicting duplicate {key}")
        return
    store[key] = value


# ---------- consensus ----------

def field_consensus(field, cand_records):
    """cand_records: list of loader records for one (date,symbol).
    Returns (status, canon_value, supporting, dissenting, provenance)."""
    by_group = defaultdict(list)
    for rec in cand_records:
        v = rec["fields"].get(field)
        if v is None:
            continue
        if field in ("open", "close") and rec["group"] == "G_FS":
            continue  # tape order unverified -> never votes O/C
        by_group[rec["group"]].append(rec)
    group_vals = {}
    prov = {}
    for g, recs in by_group.items():
        # within a lineage group, members must agree to cast one vote
        uniq = {canon(r["fields"][field]) for r in recs}
        if len(uniq) == 1:
            group_vals[g] = uniq.pop()
            prov[g] = sorted({f'{r["source"]}|{r["artifact"]}'
                              for r in recs})
        # conflicting intra-group values -> group abstains
    if not group_vals:
        return "NO_EVIDENCE", None, [], {}, {}
    counts = Counter(group_vals.values())
    best, n = counts.most_common(1)[0]
    supporting = sorted(g for g, v in group_vals.items() if v == best)
    dissenting = {g: v for g, v in group_vals.items() if v != best}
    if len(supporting) >= 2:
        return "CANDIDATE_CONSENSUS", best, supporting, dissenting, prov
    return "UNRESOLVED_SINGLE_SOURCE", None, supporting, dissenting, prov


# ---------- build ----------

def build():
    dates = missing_sessions()
    # universe: symbols present in srijan (covers all sessions)
    srijan = load_srijan(dates)
    pairs = set(srijan.keys())
    chukul = load_chukul(dates)
    zeuton = load_zeuton(pairs)
    ten_year = load_ten_year(dates, pairs)
    ibliss = load_ibliss(pairs)
    floorsheet = load_floorsheet(dates)

    # merge all votes per (date,symbol)
    allvotes = defaultdict(list)
    for store in (srijan, chukul, zeuton, ten_year, ibliss, floorsheet):
        for k, rec in store.items():
            allvotes[k].append(rec)

    ident = p312.load_identity()
    sessions = p312.load_sessions()

    # coverage matrix per date x source
    cov = {name: Counter() for name in
           ("srijan", "chukul", "zeuton", "ten_year", "ibliss",
            "floorsheet_recon")}
    for (d, s) in pairs:
        for name, store in (("srijan", srijan), ("chukul", chukul),
                            ("zeuton", zeuton), ("ten_year", ten_year),
                            ("ibliss", ibliss), ("floorsheet_recon",
                                                 floorsheet)):
            if (d, s) in store:
                cov[name][d] += 1

    candidates, outcomes = [], []
    for (d, s) in sorted(pairs):
        recs = allvotes[(d, s)]
        fields_out = {}
        for f in FIELDS:
            st, val, sup, dis, prov = field_consensus(f, recs)
            fields_out[f] = {"status": st, "value": val,
                             "supporting_groups": sup,
                             "provenance": {g: prov.get(g, []) for g in sup},
                             "dissenting": {g: canon(Decimal(str(v)))
                                            for g, v in dis.items()}}
        corr = {f: fo["value"] for f, fo in fields_out.items()
                if fo["status"] == "CANDIDATE_CONSENSUS"
                and fo["value"] is not None}
        # record-level: full candle consensus required
        candle_ok = all(f in corr for f in CANDLE_FIELDS)
        ok_geom, geom_reason = (p312.validate_candle(corr)
                                if candle_ok else (False, "incomplete_candle"))
        ok_id, id_reason = p312.identity_ok(s, d, ident)
        sess = sessions.get(d, "UNKNOWN")
        sess_ok = sess in ("VERIFIED_OPEN", "VERIFIED_EXCEPTIONAL_OPEN")
        record_status = ("RECOVERY_CANDIDATE" if candle_ok and ok_geom
                         and ok_id and sess_ok else "UNRESOLVED")
        if not candle_ok:
            geom_reason = "missing_consensus:" + ",".join(
                f for f in CANDLE_FIELDS if f not in corr)
        candidates.append({
            "gap_key": f"{d}:{s}", "trade_date": d, "symbol": s,
            "security_id": ident.get(s, {}).get("security_id"),
            "record_status": record_status,
            "completeness": "FULL_CANDLE" if record_status ==
            "RECOVERY_CANDIDATE" else "PARTIAL",
            "fields": fields_out,
            "corrected_fields": corr,
            "validation": {"geometry": geom_reason, "identity": id_reason,
                           "session_status": sess},
            "evidence_class": "SECONDARY_PUBLISHED_CONSENSUS",
            "admitted_records": 0,
        })
        for f in FIELDS:
            outcomes.append({"trade_date": d, "symbol": s, "field": f,
                             "status": fields_out[f]["status"],
                             "value": fields_out[f]["value"] or "",
                             "supporting": "|".join(
                                 fields_out[f]["supporting_groups"])})

    # source hash manifest (T14): every artifact referenced by any vote
    artifacts = set()
    for recs in allvotes.values():
        for rec in recs:
            artifacts.add((rec["artifact"], rec["source"]))
    hash_rows = []
    for artifact, source in sorted(artifacts):
        p = (ROOT / artifact) if artifact.startswith("evidence/") \
            else (ARC / artifact)
        try:
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            size = p.stat().st_size
        except OSError:
            h, size = "UNREADABLE", 0
        hash_rows.append({"artifact": artifact, "source": source,
                          "sha256": h, "bytes": size})
    with open(EV / "p315_source_hash_manifest_2026-12-01.csv",
              "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(hash_rows[0].keys()))
        w.writeheader(); w.writerows(hash_rows)

    # ---- outputs ----
    inv = [{"trade_date": d,
            "session_status": sessions.get(d, "UNKNOWN"),
            "symbols_with_any_source": len({s for (dd, s) in pairs if dd == d}),
            "floorsheet_recon_symbols": cov["floorsheet_recon"].get(d, 0),
            "chukul_symbols": cov["chukul"].get(d, 0),
            "srijan_symbols": cov["srijan"].get(d, 0)} for d in dates]
    (EV / "p315_missing_session_inventory_2026-12-01.json").write_text(
        json.dumps({"artifact": "p315_missing_session_inventory",
                    "generated": STAMP, "scope_start": SCOPE_START,
                    "source": "p157_ohlcv_coverage sessions_missing_all_bars",
                    "session_count": len(dates),
                    "sessions": inv,
                    "admitted_records": 0}, indent=1))
    with open(EV / "p315_missing_session_inventory_2026-12-01.csv",
              "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(inv[0].keys()))
        w.writeheader(); w.writerows(inv)

    with open(EV / "p315_source_coverage_matrix_2026-12-01.csv",
              "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["trade_date"] + list(cov.keys()))
        for d in dates:
            w.writerow([d] + [cov[n].get(d, 0) for n in cov])

    n_cand = sum(1 for c in candidates
                 if c["record_status"] == "RECOVERY_CANDIDATE")
    fc = Counter()
    for c in candidates:
        for f, fo in c["fields"].items():
            fc[fo["status"]] += 1

    # Compact committed package: per-field provenance strings are
    # duplicated across records; full detail goes to staging (T12).
    compact = []
    for c in candidates:
        compact.append({
            "gap_key": c["gap_key"], "trade_date": c["trade_date"],
            "symbol": c["symbol"], "security_id": c["security_id"],
            "record_status": c["record_status"],
            "completeness": c["completeness"],
            "corrected_fields": c["corrected_fields"],
            "fields": {f: {"status": fo["status"], "value": fo["value"],
                           "supporting_groups": fo["supporting_groups"],
                           "dissenting": fo["dissenting"]}
                       for f, fo in c["fields"].items()},
            "validation": c["validation"],
            "evidence_class": c["evidence_class"],
            "admitted_records": 0})
    staging_out = STG / "p315_recovery_candidates_full_2026-12-01.json"
    staging_out.parent.mkdir(parents=True, exist_ok=True)
    staging_out.write_text(json.dumps({
        "artifact": "p315_recovery_candidates_full", "generated": STAMP,
        "note": "full per-field provenance; compact copy committed at "
                "evidence/p315_recovery_candidates_2026-12-01.json",
        "candidates": candidates, "admitted_records": 0}, indent=1))
    # shard committed JSON by year (keeps each artifact reasonably sized)
    by_year = defaultdict(list)
    for c in compact:
        by_year[c["trade_date"][:4]].append(c)
    year_files = {}
    for y, rows in sorted(by_year.items()):
        name = f"p315_recovery_candidates_{y}_2026-12-01.json"
        (EV / name).write_text(json.dumps({
            "artifact": f"p315_recovery_candidates_{y}", "year": y,
            "generated": STAMP,
            "methodology_version": "p315_historical_recovery_v1",
            "approval_contract": "p150.approval.v1",
            "records": len(rows), "candidates": rows,
            "admitted_records": 0}, indent=1))
        year_files[y] = name
    (EV / "p315_recovery_candidates_2026-12-01.json").write_text(json.dumps({
        "artifact": "p315_recovery_candidates", "generated": STAMP,
        "methodology_version": "p315_historical_recovery_v1",
        "approval_contract": "p150.approval.v1",
        "lineage_groups": {
            "G_SRIJAN": "srijan+zeuton+ibliss (documented same lineage)",
            "G_CHUKUL": "chukul_historydata+ten_year(chukul_*)",
            "G_FS": "p213 floorsheet recon; H/L/V/T only"},
        "full_provenance_artifact": str(staging_out),
        "year_shards": year_files,
        "record_candidates": n_cand,
        "symbol_date_pairs": len(compact),
        "field_status_counts": dict(fc),
        "admitted_records": 0}, indent=1))
    with open(EV / "p315_recovery_candidates_2026-12-01.csv",
              "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["trade_date", "symbol", "field", "status", "value",
                    "supporting_groups"])
        w.writerows([[o["trade_date"], o["symbol"], o["field"],
                      o["status"], o["value"], o["supporting"]]
                     for o in outcomes])

    report = {
        "artifact": "p315_acquisition_report", "generated": STAMP,
        "scope": {"start": SCOPE_START,
                  "sessions_missing_all_bars": len(dates),
                  "first": dates[0], "last": dates[-1]},
        "acquisition": {
            "nepse_official_today_price":
                "BLOCKED_NO_HISTORICAL_DEPTH — endpoint serves 'today' "
                "snapshots only; pinned captures cover 2025-11-27→"
                "2026-11-27 daily increments, cannot query arbitrary "
                "past sessions",
            "new_downloads": 0,
            "note": "all 153 sessions already present in staged "
                    "secondary sources; no duplicate downloads performed",
        },
        "staged_source_coverage": {
            "srijan_sessions": sum(1 for d in dates if cov["srijan"].get(d)),
            "chukul_sessions": sum(1 for d in dates if cov["chukul"].get(d)),
            "floorsheet_recon_sessions":
                sum(1 for d in dates if cov["floorsheet_recon"].get(d)),
            "sharesansar_sessions": "Tier-D corroboration only",
        },
        "bytes_downloaded": 0,
        "source_artifacts_hashed": len(hash_rows),
        "source_hash_manifest":
            "evidence/p315_source_hash_manifest_2026-12-01.csv",
        "records": {
            "symbol_date_pairs_evaluated": len(pairs),
            "recovery_candidates": n_cand,
            "unresolved_pairs": len(pairs) - n_cand,
        },
        "field_status_counts": dict(fc),
        "admitted_records": 0, "production_activation": False,
    }
    (EV / "p315_acquisition_report_2026-12-01.json").write_text(
        json.dumps(report, indent=1))
    print(json.dumps(report["records"]))
    print(json.dumps(report["field_status_counts"]))


if __name__ == "__main__":
    build()
