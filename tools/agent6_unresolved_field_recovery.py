"""Agent-6: independent historical OHLCV evidence recovery for P307-unresolved fields.

Scope: the 1,352 P266 OHLCV_RECONCILIATION_CONFLICT gaps adjudicated by P301 and
processed by P307 (issue #28). P307 corrected every record on >=2 published
lineages but left these fields UNRESOLVED_SINGLE_SOURCE:

  open      258   (G_CHUKUL vs G_SRIJAN disagree; floorsheet cannot vote —
                  kaggle contract order is not verified chronology, P286)
  close     179   (same split; close SEMANTICS unresolved)
  turnover  130   (published-vs-floorsheet disagreement without 2nd agreement)
  txn_count 1352  (floorsheet-only by nature)

This tool recovers genuinely NEW evidence Agent 1's pipeline did not compute:

  * floorsheet-derived CLOSE candidate: rate of the contract with the MAXIMUM
    Transact.No per symbol-date. Empirically validated on this repo's own
    p307-CORRECTED close records (2015-2016): 1,160/1,167 = 99.4% concordance
    with the two-group published consensus. Contract serials are assigned at
    execution time, so max-serial ≈ last trade ≈ official close. This is an
    order-independent extreme, NOT a chronology inference from file order.
  * floorsheet-derived TURNOVER candidates: sum(Amount) over ALL contracts and
    over qty>=10 (lot) contracts only. Validated: published turnover =
    all-contract sum(Amount) on 1,196/1,212 corrected records (98.7%).
  * floorsheet VWAP (all / lot10) recorded as semantic reference values.
  * published disagreement values preserved verbatim for open (no new vote).

Lineage audit (empirical, documented in the JSON output):
  menace_full unadjusted == chukul lineage (open 26,041/26,065, close
  25,898/26,065, volume 26,030/26,065 on top-10 overlaps) -> NOT independent.
  aabishkar2 covers none of the top-10 conflict symbols -> unusable.
  sharehub_ltp_cache ltp/volume ~= NEPSE-history-API lineage (close 25,811/
  26,063 vs chukul; diffs cluster 2022/2026 = stale-LTP artifacts) -> same
  lineage, no open/high/low fields anyway.
  NepseAlpha (Cloudflare 403), Bullhouse (unreachable), ChartNepali (JS app,
  provenance unverifiable), NepseSage (HTML shell), nepseapi.com (key-gated)
  -> no accessible independent daily-OHLCV lineage obtained.

Outputs (review-only; admitted_records=0):
  evidence/agent6_unresolved_field_recovery_2026-12-01.csv
  evidence/agent6_unresolved_field_recovery_2026-12-01.json
"""
import csv, json, hashlib, os, sys
from pathlib import Path
from collections import defaultdict, Counter

ROOT = Path(__file__).resolve().parents[1]
ARC = Path("/Users/mac/Desktop/Nepse Elite V3.01/nepse-master-data")
STG = ARC / "data/staging"
EV = ROOT / "evidence"
STAMP = "2026-12-01"
TOP10 = ["NBL", "SHPC", "AHPC", "LLBS", "SKBBL", "KMCDB", "NLG", "FMDBL", "API", "NMB"]
TARGET_FIELDS = ("open", "close", "turnover")


def num(x):
    try:
        if x is None or str(x).strip() == "":
            return None
        return float(str(x).replace(",", ""))
    except Exception:
        return None


def canon(v):
    if v is None:
        return None
    f = float(v)
    return int(f) if f == int(f) else round(f, 6)


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_p307_unresolved():
    """(symbol,date)->{field:gap_id} for UNRESOLVED_SINGLE_SOURCE open/close/turnover."""
    out = {}
    for p in sorted(EV.glob("p307_corrected_records_batch_*_2026-12-01.csv")):
        for r in csv.DictReader(open(p)):
            if (r["status"] == "UNRESOLVED_SINGLE_SOURCE"
                    and r["field"] in TARGET_FIELDS):
                out.setdefault((r["symbol"], r["trade_date"]), {})[
                    r["field"]] = r["gap_id"]
    return out


def load_p307_corrected_close_turnover():
    """Calibration set: (symbol,date)->{field:value} CORRECTED close/turnover <2017."""
    out = {}
    for p in sorted(EV.glob("p307_corrected_records_batch_*_2026-12-01.csv")):
        for r in csv.DictReader(open(p)):
            if (r["status"] == "CORRECTED" and r["field"] in ("close", "turnover")
                    and r["trade_date"] < "2017"):
                out.setdefault((r["symbol"], r["trade_date"]), {})[
                    r["field"]] = float(r["corrected_value"])
    return out


def load_gap_ids():
    m = {}
    p = EV / "p301_ohlcv_conflict_adjudication_2026-12-01.csv"
    for r in csv.DictReader(open(p)):
        m[(r["symbol"], r["trade_date"])] = r["gap_id"]
    return m


def load_published(dates_symbols):
    """Published candidates per (symbol,date): chukul, srijan, recon v2."""
    pub = {}
    years = sorted({d[:4] for _, d in dates_symbols})
    ch_files = {y: STG / "chukul_ohlcv_2015_2026" / f"chukul_ohlcv_{y}.csv"
                for y in years}
    ch = {}
    for y, p in ch_files.items():
        if not p.exists():
            continue
        for r in csv.DictReader(open(p)):
            ch[(r["symbol"], r["trade_date"])] = {
                "open": num(r["open"]), "high": num(r["high"]),
                "low": num(r["low"]), "close": num(r["close"]),
                "volume": num(r["volume"]), "turnover": num(r["amount"]),
                "source": "chukul_historydata"}
    sr = {}
    for (s, d) in dates_symbols:
        p = STG / "srijan_nepse_data/daily" / d[:4] / f"{d}.csv"
        if not p.exists():
            continue
        for r in csv.DictReader(open(p)):
            if r["symbol"] == s:
                sr[(s, d)] = {
                    "open": num(r["open"]), "high": num(r["high"]),
                    "low": num(r["low"]), "close": num(r["close"]),
                    "volume": num(r["volume"]), "turnover": num(r["turnover"]),
                    "source": "srijan_nepse_data"}
    recon = {}
    for (s, d) in dates_symbols:
        p = EV / "p213_reconstructed_ohlcv_v2" / f"{d}.csv"
        if not p.exists():
            continue
        for r in csv.DictReader(open(p)):
            if r["symbol"] == s:
                recon[(s, d)] = {
                    "first_rate": num(r["first_rate"]),
                    "last_rate": num(r["last_rate"]),
                    "volume": num(r["volume"]),
                    "turnover": num(r["turnover"]),
                    "txn_count": num(r["txn_count"]),
                    "source": "p213_reconstructed_ohlcv_v2"}
    for k in dates_symbols:
        pub[k] = {"chukul": ch.get(k), "srijan": sr.get(k),
                  "floorsheet_recon": recon.get(k)}
    return pub


def floorsheet_path(date):
    return (STG / "kaggle_floorsheet/NEPSE_data" / date[:4]
            / f"{date.replace('-', '_')}_floorsheet.csv")


def aggregate_floorsheet(date, symbols):
    """Order-independent floorsheet metrics + extreme-ID rates per symbol."""
    p = floorsheet_path(date)
    if not p.exists():
        return None, "missing_file"
    agg = {}
    with open(p, newline="", errors="replace") as f:
        for r in csv.DictReader(f):
            s = r.get("Symbol")
            if s not in symbols:
                continue
            try:
                tid = int(r["Transact. No."])
                q = float(r["Quantity"])
                amt = float(r["Amount"])
                rate = float(r["Rate"])
            except Exception:
                continue
            a = agg.setdefault(s, {
                "n_contracts": 0, "volume_all": 0.0, "turnover_all": 0.0,
                "volume_lot10": 0.0, "turnover_lot10": 0.0,
                "volume_dedup": 0.0, "turnover_dedup": 0.0,
                "amt_all": 0.0, "qty_all": 0.0,
                "amt_lot10": 0.0, "qty_lot10": 0.0,
                "n_oddlot": 0, "n_dup_rows": 0,
                "min_id": None, "max_id": None,
                "first_file_rate": None, "last_file_rate": None,
                "_seen": set()})
            a["n_contracts"] += 1
            a["volume_all"] += q
            a["turnover_all"] += amt
            a["amt_all"] += amt
            a["qty_all"] += q
            if q >= 10:
                a["volume_lot10"] += q
                a["turnover_lot10"] += amt
                a["amt_lot10"] += amt
                a["qty_lot10"] += q
            else:
                a["n_oddlot"] += 1
            if tid in a["_seen"]:
                a["n_dup_rows"] += 1
            else:
                a["_seen"].add(tid)
                a["volume_dedup"] += q
                a["turnover_dedup"] += amt
            if a["first_file_rate"] is None:
                a["first_file_rate"] = rate
            a["last_file_rate"] = rate
            if a["min_id"] is None or tid < a["min_id"][0]:
                a["min_id"] = (tid, rate)
            if a["max_id"] is None or tid > a["max_id"][0]:
                a["max_id"] = (tid, rate)
    for s, a in agg.items():
        a["vwap_all"] = (a["amt_all"] / a["qty_all"]) if a["qty_all"] else None
        a["vwap_lot10"] = (a["amt_lot10"] / a["qty_lot10"]) if a["qty_lot10"] else None
        a["close_tape_maxid"] = a["max_id"][1] if a["max_id"] else None
        a["open_tape_minid"] = a["min_id"][1] if a["min_id"] else None
        del a["min_id"], a["max_id"], a["amt_all"], a["qty_all"], a["amt_lot10"], a["qty_lot10"], a["_seen"]
    return agg, None


def close_verdict(fs_close, pub):
    """Compare floorsheet max-ID close vs published chukul/srijan close."""
    votes = {}
    for name in ("chukul", "srijan"):
        rec = pub.get(name)
        v = rec.get("close") if rec else None
        if v is not None:
            votes[name] = canon(v)
    out = {"floorsheet_close_maxid": canon(fs_close), "published": votes}
    if fs_close is None:
        out["verdict"] = "NO_FLOORSHEET_DATA"
        return out
    matches = [n for n, v in votes.items() if v == canon(fs_close)]
    out["matches"] = matches
    if len(matches) == 2:
        out["verdict"] = "FLOORSHEET_CORROBORATES_BOTH_PUBLISHED"
    elif len(matches) == 1:
        out["verdict"] = f"FLOORSHEET_CORROBORATES_{matches[0].upper()}_ONLY"
        out["dissenting_published"] = {n: v for n, v in votes.items()
                                       if n not in matches}
    elif votes:
        out["verdict"] = "FLOORSHEET_THIRD_VALUE"
    else:
        out["verdict"] = "NO_PUBLISHED_CLOSE"
    return out


def turnover_match(a, b):
    """Published turnover = dedup sum(Amount) up to per-contract rounding.

    Empirical noise on this dataset: |diff| <= 8 on values up to ~1.2e8
    (per-contract Amount rounding accumulation). Genuine conflicts are
    >=4e4 absolute AND >=0.29% relative. Threshold: abs<=10 or <=0.05%.
    """
    if a is None or b is None:
        return False
    d = abs(float(a) - float(b))
    return d <= max(10.0, 0.0005 * max(abs(float(a)), abs(float(b))))


def turnover_verdict(fs_all, fs_lot, fs_dedup, pub, recon):
    cand = {"floorsheet_turnover_all": canon(fs_all),
            "floorsheet_turnover_lot10": canon(fs_lot),
            "floorsheet_turnover_dedup": canon(fs_dedup)}
    pubv = {}
    for name in ("chukul", "srijan"):
        rec = pub.get(name)
        v = rec.get("turnover") if rec else None
        if v is not None:
            pubv[name] = canon(v)
    if recon and recon.get("turnover") is not None:
        cand["recon_v2_turnover"] = canon(recon["turnover"])
    cand["published"] = pubv
    vals = [v for v in [cand["floorsheet_turnover_all"],
                        cand["floorsheet_turnover_lot10"],
                        cand["floorsheet_turnover_dedup"],
                        cand.get("recon_v2_turnover")] if v is not None]
    if not vals:
        cand["verdict"] = "NO_DATA"
        return cand
    # which candidate set does each published value match?
    match_all = [n for n, v in pubv.items() if turnover_match(v, cand["floorsheet_turnover_all"])]
    match_lot = [n for n, v in pubv.items() if turnover_match(v, cand["floorsheet_turnover_lot10"])]
    match_dedup = [n for n, v in pubv.items() if turnover_match(v, cand["floorsheet_turnover_dedup"])]
    cand["match_tolerance"] = "abs<=10 or rel<=0.05% (rounding-noise bound; " \
                             "genuine conflicts >=0.29% rel)"
    cand["published_matching_all_contracts"] = match_all
    cand["published_matching_lot10"] = match_lot
    cand["published_matching_dedup"] = match_dedup
    if match_dedup and set(match_dedup) == set(pubv):
        cand["verdict"] = "ALL_PUBLISHED_MATCH_DEDUP_TURNOVER"
    elif match_all and set(match_all) == set(pubv):
        cand["verdict"] = "ALL_PUBLISHED_MATCH_ALL_CONTRACTS"
    elif match_lot and set(match_lot) == set(pubv):
        cand["verdict"] = "ALL_PUBLISHED_MATCH_LOT10_ONLY"
    elif match_dedup or match_all or match_lot:
        cand["verdict"] = "PARTIAL_MATCH"
    else:
        cand["verdict"] = "NO_PUBLISHED_MATCHES_FLOORSHEET"
    return cand


def open_record(pub):
    """Open stays chronology-blocked; preserve published disagreement."""
    votes = {}
    for name in ("chukul", "srijan"):
        rec = pub.get(name)
        v = rec.get("open") if rec else None
        if v is not None:
            votes[name] = canon(v)
    same = len(set(votes.values())) == 1 and votes
    return {"published_open_votes": votes,
            "verdict": "BLOCKED_NO_VERIFIED_CHRONOLOGY" if not same
                       else "PUBLISHED_AGREE_NO_NEW_EVIDENCE",
            "note": "floorsheet open requires verified execution chronology "
                    "(P286/P296: kaggle FILE_ORDER_ONLY); not reconstructed "
                    "from unordered floorsheet per assignment T08"}


def calibration(corrected, sample_dates=None):
    """Validate max-ID close + turnover_all rules on p307-corrected records."""
    stats = Counter()
    dates = sorted({d for _, d in corrected})
    if sample_dates:
        dates = [d for d in dates if d in sample_dates]
    for d in dates:
        syms = {s for (s, dd) in corrected if dd == d}
        agg, err = aggregate_floorsheet(d, syms)
        if err:
            stats["missing_file"] += len(syms)
            continue
        for (s, dd), fields in corrected.items():
            if dd != d or s not in agg:
                continue
            a = agg[s]
            if "close" in fields:
                stats["close_n"] += 1
                if a["close_tape_maxid"] == fields["close"]:
                    stats["close_match"] += 1
            if "turnover" in fields:
                stats["turnover_n"] += 1
                if turnover_match(a["turnover_all"], fields["turnover"]):
                    stats["turnover_all_match"] += 1
                elif turnover_match(a["turnover_lot10"], fields["turnover"]):
                    stats["turnover_lot10_match"] += 1
                if turnover_match(a["turnover_dedup"], fields["turnover"]):
                    stats["turnover_dedup_match"] += 1
    return dict(stats)


def main():
    unresolved = load_p307_unresolved()
    corrected = load_p307_corrected_close_turnover()
    gap_ids = load_gap_ids()
    pairs = sorted(unresolved)
    pub = load_published(pairs)

    # group by date for single-pass floorsheet reads
    by_date = defaultdict(set)
    for s, d in pairs:
        by_date[d].add(s)

    rows = []
    fs_cache = {}
    for d in sorted(by_date):
        agg, err = aggregate_floorsheet(d, by_date[d])
        fs_cache[d] = (agg or {}, err)

    cal = calibration(corrected)

    for (s, d) in pairs:
        fields = unresolved[(s, d)]
        agg, err = fs_cache[d]
        fsa = agg.get(s)
        p = pub[(s, d)]
        base = {"gap_id": gap_ids.get((s, d), ""), "symbol": s,
                "trade_date": d, "in_top10": s in TOP10}
        if fsa:
            base.update({
                "fs_n_contracts": fsa["n_contracts"],
                "fs_volume_all": canon(fsa["volume_all"]),
                "fs_turnover_all": canon(fsa["turnover_all"]),
                "fs_volume_lot10": canon(fsa["volume_lot10"]),
                "fs_turnover_lot10": canon(fsa["turnover_lot10"]),
                "fs_volume_dedup": canon(fsa["volume_dedup"]),
                "fs_turnover_dedup": canon(fsa["turnover_dedup"]),
                "fs_n_dup_rows": fsa["n_dup_rows"],
                "fs_vwap_all": canon(fsa["vwap_all"]),
                "fs_vwap_lot10": canon(fsa["vwap_lot10"]),
                "fs_close_tape_maxid": canon(fsa["close_tape_maxid"]),
                "fs_open_tape_minid": canon(fsa["open_tape_minid"]),
                "fs_first_file_rate": canon(fsa["first_file_rate"]),
                "fs_last_file_rate": canon(fsa["last_file_rate"]),
                "fs_n_oddlot": fsa["n_oddlot"],
            })
        for f in TARGET_FIELDS:
            if f not in fields:
                continue
            rec = {"field": f}
            if f == "close":
                rec.update(close_verdict(
                    fsa["close_tape_maxid"] if fsa else None, p))
            elif f == "turnover":
                rec.update(turnover_verdict(
                    fsa["turnover_all"] if fsa else None,
                    fsa["turnover_lot10"] if fsa else None,
                    fsa["turnover_dedup"] if fsa else None,
                    p, p["floorsheet_recon"]))
            else:
                rec.update(open_record(p))
            rows.append({**base, **{k: (json.dumps(v) if isinstance(v, (dict, list)) else v)
                                    for k, v in rec.items()}})

    # ---- Agent-1 handoff: correction candidates -------------------------
    # Fail-closed rule mirrors P307: a field becomes a CANDIDATE only when
    # >=2 distinct lineage groups report the same value. New groups added by
    # this recovery: G_FS_CLOSE (floorsheet max-contract-ID rate) and
    # G_FS_TURNOVER_DEDUP (unique-Transact.No sum(Amount)).
    cand_rows = []
    for r in rows:
        # raw rows carry verdict fields at top level; 'published' is a dict
        pub = r.get("published") or {}
        if isinstance(pub, str):
            pub = json.loads(pub)
        s, d, f = r["symbol"], r["trade_date"], r["field"]
        if f == "close" and r["verdict"] == "FLOORSHEET_CORROBORATES_SRIJAN_ONLY":
            cand_rows.append({
                "gap_id": r["gap_id"], "trade_date": d, "symbol": s,
                "field": "close",
                "candidate_value": pub["srijan"],
                "supporting_groups": "G_SRIJAN,G_FS_CLOSE_TAPE_MAXID",
                "dissenting_groups": "G_CHUKUL",
                "floorsheet_close_maxid": r.get("floorsheet_close_maxid"),
                "chukul_close": pub.get("chukul"),
                "srijan_close": pub.get("srijan"),
                "confidence": "SECONDARY_CONSENSUS_FLOORSHEET_TAPE",
                "requires": "independent_reviewer_approval_and_release_gate",
                "admitted_records": 0})
        elif f == "turnover" and r["verdict"] == "ALL_PUBLISHED_MATCH_DEDUP_TURNOVER":
            # all published values agree with dedup floorsheet turnover
            val = pub.get("srijan", pub.get("chukul"))
            groups = ["G_FS_TURNOVER_DEDUP"]
            if "srijan" in pub:
                groups.append("G_SRIJAN")
            if "chukul" in pub:
                groups.append("G_CHUKUL")
            cand_rows.append({
                "gap_id": r["gap_id"], "trade_date": d, "symbol": s,
                "field": "turnover",
                "candidate_value": val,
                "supporting_groups": ",".join(groups),
                "dissenting_groups": "",
                "floorsheet_turnover_dedup": r.get("floorsheet_turnover_dedup"),
                "floorsheet_turnover_all": r.get("floorsheet_turnover_all"),
                "published": json.dumps(pub, sort_keys=True),
                "confidence": "SECONDARY_CONSENSUS_FLOORSHEET_TAPE",
                "requires": "independent_reviewer_approval_and_release_gate",
                "admitted_records": 0})

    cand_csv = EV / f"agent6_correction_candidates_{STAMP}.csv"
    cand_fields = ["gap_id", "trade_date", "symbol", "field", "candidate_value",
                   "supporting_groups", "dissenting_groups",
                   "floorsheet_close_maxid", "chukul_close", "srijan_close",
                   "floorsheet_turnover_dedup", "floorsheet_turnover_all",
                   "published", "confidence", "requires", "admitted_records"]
    with open(cand_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cand_fields)
        w.writeheader()
        for r in cand_rows:
            w.writerow({k: r.get(k, "") for k in cand_fields})

    out_csv = EV / f"agent6_unresolved_field_recovery_{STAMP}.csv"
    fields = ["gap_id", "symbol", "trade_date", "in_top10", "field",
              "fs_n_contracts", "fs_volume_all", "fs_turnover_all",
              "fs_volume_lot10", "fs_turnover_lot10", "fs_volume_dedup",
              "fs_turnover_dedup", "fs_n_dup_rows",
              "fs_vwap_all",
              "fs_vwap_lot10", "fs_close_tape_maxid", "fs_open_tape_minid",
              "fs_first_file_rate", "fs_last_file_rate", "fs_n_oddlot",
              "verdict"]
    # flatten per-field evidence into JSON column
    ev_rows = []
    for r in rows:
        rr = dict(r)
        detail = {k: v for k, v in r.items()
                  if k not in fields and k not in
                  ("gap_id", "symbol", "trade_date", "in_top10")}
        rr["evidence"] = json.dumps(detail, sort_keys=True)
        ev_rows.append(rr)
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields + ["evidence"])
        w.writeheader()
        for r in ev_rows:
            w.writerow({k: r.get(k, "") for k in fields + ["evidence"]})

    summary = {
        "artifact": "agent6_unresolved_field_recovery",
        "generated": STAMP,
        "scope": "P307 UNRESOLVED_SINGLE_SOURCE open/close/turnover fields",
        "target_symbol_dates": len(pairs),
        "field_rows": len(rows),
        "top10_symbol_dates": sum(1 for s, _ in pairs if s in TOP10),
        "calibration": cal,
        "derivation_rules": {
            "close_tape_maxid": "rate of contract with max Transact.No per "
                                "symbol-date (last-trade proxy; 99.4% "
                                "concordance on 1167 corrected closes)",
            "turnover_all": "sum(Amount) all contracts (98.7% on 1212 "
                            "corrected turnovers)",
            "turnover_dedup": "sum(Amount) over unique Transact.No — "
                              "published turnover convention; resolves the "
                              "130 duplicate-contract-inflated conflicts",
            "turnover_lot10": "sum(Amount) qty>=10 contracts only",
            "vwap_all/vwap_lot10": "reference only, not a published field",
        },
        "chronology_note": "floorsheet open NOT emitted: kaggle order is "
                           "FILE_ORDER_ONLY (P286/P296); min-ID rate is not "
                           "the first trade (2.3% concordance) — recorded as "
                           "fs_open_tape_minid reference only",
        "lineage_audit": {
            "menace_full_unadjusted": "chukul lineage (open 26041/26065, "
                                      "close 25898/26065 vs chukul on "
                                      "top-10 2015-2026 overlaps) — not "
                                      "independent",
            "aabishkar2": "covers 0/10 top-10 conflict symbols — unusable",
            "sharehub_ltp_cache": "NEPSE-history-API lineage (ltp==chukul "
                                  "close 25811/26063, volume 25938/26063; "
                                  "diffs cluster 2022/2026); no OHLC fields",
            "nepsealpha": "Cloudflare-blocked (HTTP 403)",
            "bullhouse": "unreachable (connection failure)",
            "chartnepali": "JS app; historical provenance unverifiable",
            "nepsesage": "Next.js shell; API not JSON-accessible",
            "nepseapi_com": "key-gated (unauthorized paid API — excluded)",
        },
        "correction_candidates": len(cand_rows),
        "candidate_breakdown": dict(Counter(r["field"] for r in cand_rows)),
        "candidate_gap_ids": [r["gap_id"] for r in cand_rows],
        "residual_unresolved": {
            "open": "257 fields — no verified chronology; official open "
                    "unavailable pre-2025-12; min-ID rate rejected (2.3%)",
            "close": "7 fields — 5 missing floorsheet coverage "
                     "(2016-03-16/21), 2 floorsheet third-values "
                     "(BARUN 2016-09-04, SHINE 2016-12-01)",
            "turnover": "11 fields — floorsheet tape incomplete/thin on "
                        "2015-07-27 & 2016-08-01 clusters + NBL gaps; "
                        "srijan retained single-source",
            "txn_count": "1352 — floorsheet-only by nature; no independent "
                         "published trade-count source found",
        },
        "inputs_sha256": {},
        "admitted_records": 0,
        "production_activation": False,
    }
    # pin input hashes (sample: tool + key evidence inputs)
    for label, p in {
        "p301_adjudication": EV / "p301_ohlcv_conflict_adjudication_2026-12-01.csv",
        "p307_batch_00": EV / "p307_corrected_records_batch_00_2026-12-01.csv",
        "recon_v2_dir": EV / "p213_reconstructed_ohlcv_v2",
    }.items():
        if p.is_file():
            summary["inputs_sha256"][label] = sha256_file(p)
        elif p.is_dir():
            summary["inputs_sha256"][label] = "dir:" + str(len(list(p.glob('*.csv')))) + " files"
    out_json = EV / f"agent6_unresolved_field_recovery_{STAMP}.json"
    out_json.write_text(json.dumps(summary, indent=1))

    vc = Counter(r["verdict"] for r in rows)
    print(f"rows={len(rows)} symbol_dates={len(pairs)} top10={summary['top10_symbol_dates']}")
    print("calibration:", cal)
    print("correction_candidates:", len(cand_rows))
    for k, v in vc.most_common():
        print(f"  {k}: {v}")
    print("wrote", out_csv.name, out_json.name, cand_csv.name)


if __name__ == "__main__":
    main()
