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
from decimal import Decimal
from pathlib import Path
from collections import defaultdict, Counter

ROOT = Path(__file__).resolve().parents[1]
ARC = Path(__import__("os").environ.get(
    "NEPSE_MASTER_DATA_ROOT", Path(__file__).resolve().parents[1]))
STG = ARC / "data/staging"
EV = ROOT / "evidence"
STAMP = "2026-12-01"
TOP10 = ["NBL", "SHPC", "AHPC", "LLBS", "SKBBL", "KMCDB", "NLG", "FMDBL", "API", "NMB"]
TARGET_FIELDS = ("open", "close", "turnover")


def num(x):
    """Exact decimal parse — no binary float anywhere in evidence math (T05)."""
    try:
        if x is None or str(x).strip() == "":
            return None
        return Decimal(str(x).replace(",", "").strip())
    except Exception:
        return None


def canon(v):
    """Canonical output: int when integral else normalized decimal string."""
    if v is None:
        return None
    d = v if isinstance(v, Decimal) else Decimal(str(v))
    d = d.normalize()
    if d == d.to_integral_value():
        return int(d)
    return format(d.normalize(), "f")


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
                    r["field"]] = Decimal(r["corrected_value"])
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


D0 = Decimal("0")


def aggregate_floorsheet(date, symbols, collect_bindings=False):
    """Order-independent floorsheet metrics + extreme-ID rates per symbol.

    All arithmetic in Decimal (T05). When collect_bindings=True, also keeps
    per-symbol source-row bindings: the max-Transact.No contract row (close
    candidate) and duplicate-contract groups (turnover dedup evidence) (T04/T06).
    """
    p = floorsheet_path(date)
    if not p.exists():
        return None, "missing_file"
    file_sha = sha256_file(p)
    agg = {}
    with open(p, newline="", errors="replace") as f:
        for lineno, r in enumerate(csv.DictReader(f), start=2):
            s = r.get("Symbol")
            if s not in symbols:
                continue
            try:
                tid = int(r["Transact. No."])
                q = num(r["Quantity"])
                amt = num(r["Amount"])
                rate = num(r["Rate"])
            except Exception:
                continue
            if q is None or amt is None or rate is None:
                continue
            a = agg.setdefault(s, {
                "n_contracts": 0, "volume_all": D0, "turnover_all": D0,
                "volume_lot10": D0, "turnover_lot10": D0,
                "volume_dedup": D0, "turnover_dedup": D0,
                "amt_all": D0, "qty_all": D0,
                "amt_lot10": D0, "qty_lot10": D0,
                "n_oddlot": 0, "n_dup_rows": 0,
                "min_id": None, "max_id": None,
                "first_file_rate": None, "last_file_rate": None,
                "_seen": {}, "_dup_groups": defaultdict(list),
                "_max_row": None})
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
                if collect_bindings:
                    a["_dup_groups"][tid].append(
                        {"row": lineno, "qty": str(q), "rate": str(rate),
                         "amount": str(amt)})
            else:
                a["_seen"][tid] = {"row": lineno, "qty": q, "rate": rate,
                                   "amount": amt}
                a["volume_dedup"] += q
                a["turnover_dedup"] += amt
            if a["first_file_rate"] is None:
                a["first_file_rate"] = rate
            a["last_file_rate"] = rate
            if a["min_id"] is None or tid < a["min_id"][0]:
                a["min_id"] = (tid, rate)
            if a["max_id"] is None or tid > a["max_id"][0]:
                a["max_id"] = (tid, rate, q, amt, lineno,
                               r.get("Buyer"), r.get("Seller"))
    for s, a in agg.items():
        a["vwap_all"] = (a["amt_all"] / a["qty_all"]) if a["qty_all"] else None
        a["vwap_lot10"] = (a["amt_lot10"] / a["qty_lot10"]) if a["qty_lot10"] else None
        a["close_tape_maxid"] = a["max_id"][1] if a["max_id"] else None
        a["open_tape_minid"] = a["min_id"][1] if a["min_id"] else None
        if collect_bindings:
            tid, rate, q, amt, ln, buyer, seller = a["max_id"]
            a["binding_close"] = {
                "transact_no": tid, "rate": str(rate), "qty": str(q),
                "amount": str(amt), "file_row": ln,
                "buyer": buyer, "seller": seller}
            dups = []
            for dtid, rows in a["_dup_groups"].items():
                first = a["_seen"].get(dtid)
                dups.append({
                    "transact_no": dtid,
                    "dup_rows": len(rows) + (1 if first else 0),
                    "kept_row": first["row"] if first else None,
                    "kept_qty": str(first["qty"]) if first else None,
                    "kept_rate": str(first["rate"]) if first else None,
                    "kept_amount": str(first["amount"]) if first else None,
                    "extra_rows": rows})
            a["binding_turnover"] = {
                "n_contracts_raw": a["n_contracts"],
                "n_unique_contracts": len(a["_seen"]),
                "n_dup_rows": a["n_dup_rows"],
                "dup_groups": dups}
        del a["min_id"], a["max_id"], a["amt_all"], a["qty_all"], \
            a["amt_lot10"], a["qty_lot10"], a["_seen"], a["_dup_groups"], \
            a["_max_row"]
        a["source_file"] = str(p)
        a["source_sha256"] = file_sha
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


TOL_ABS = Decimal("10")
TOL_REL = Decimal("0.0005")  # 0.05%


def turnover_match(a, b):
    """Published turnover = dedup sum(Amount) up to per-contract rounding.

    Exact-Decimal comparison first; tolerance only for documented rounding
    noise (|diff| <= 10 or <=0.05% relative — T05: tolerance is NEVER exact
    consensus and is flagged as such downstream).
    """
    if a is None or b is None:
        return False
    da = a if isinstance(a, Decimal) else Decimal(str(a))
    db = b if isinstance(b, Decimal) else Decimal(str(b))
    d = abs(da - db)
    return d <= max(TOL_ABS, TOL_REL * max(abs(da), abs(db)))


def turnover_match_kind(a, b):
    """'EXACT', 'TOLERANCE' or None — distinguishes exact agreement from
    tolerance-based agreement (T04)."""
    if a is None or b is None:
        return None
    da = a if isinstance(a, Decimal) else Decimal(str(a))
    db = b if isinstance(b, Decimal) else Decimal(str(b))
    if da == db:
        return "EXACT"
    if turnover_match(da, db):
        return "TOLERANCE"
    return None


def turnover_verdict(fs_all, fs_lot, fs_dedup, pub, recon):
    cand = {"floorsheet_turnover_all": canon(fs_all),
            "floorsheet_turnover_lot10": canon(fs_lot),
            "floorsheet_turnover_dedup": canon(fs_dedup)}
    pubv_raw = {}
    pubv = {}
    for name in ("chukul", "srijan"):
        rec = pub.get(name)
        v = rec.get("turnover") if rec else None
        if v is not None:
            pubv_raw[name] = v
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
    # which candidate set does each published value match, and how (T04)
    def _matches(target):
        out = []
        kinds = {}
        for n, v in pubv_raw.items():
            k = turnover_match_kind(v, target)
            if k:
                out.append(n)
                kinds[n] = k
        return out, kinds
    match_all, kinds_all = _matches(fs_all)
    match_lot, kinds_lot = _matches(fs_lot)
    match_dedup, kinds_dedup = _matches(fs_dedup)
    cand["match_tolerance"] = "abs<=10 or rel<=0.05% (rounding-noise bound; " \
                             "genuine conflicts >=0.29% rel); EXACT vs " \
                             "TOLERANCE distinguished per source"
    cand["published_matching_all_contracts"] = match_all
    cand["published_matching_lot10"] = match_lot
    cand["published_matching_dedup"] = match_dedup
    cand["dedup_match_kinds"] = kinds_dedup
    cand["all_match_kinds"] = kinds_all
    cand["lot_match_kinds"] = kinds_lot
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
    same = len(votes) >= 2 and len(set(votes.values())) == 1
    if len(votes) < 2:
        verdict = "SINGLE_PUBLISHED_SOURCE_NO_NEW_EVIDENCE"
    elif same:
        verdict = "PUBLISHED_AGREE_NO_NEW_EVIDENCE"
    else:
        verdict = "BLOCKED_NO_VERIFIED_CHRONOLOGY"
    return {"published_open_votes": votes,
            "verdict": verdict,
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
        agg, err = aggregate_floorsheet(d, by_date[d], collect_bindings=True)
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
                "fs_source_file": fsa.get("source_file", ""),
                "fs_source_sha256": fsa.get("source_sha256", ""),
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
    EVIDENCE_CLASS = ("DERIVATION_FROM_EXISTING_FLOORSHEET — not a new "
                      "independent source acquisition; computed from the "
                      "kaggle/merolagani_csv contract tape already staged "
                      "(P213 recon lineage). Not exchange-certified: the "
                      "floorsheet mirror's upstream official provenance is "
                      "unverified.")
    cand_rows = []
    for r in rows:
        # raw rows carry verdict fields at top level; 'published' is a dict
        pub = r.get("published") or {}
        if isinstance(pub, str):
            pub = json.loads(pub)
        s, d, f = r["symbol"], r["trade_date"], r["field"]
        fsa = (fs_cache.get(d, ({}, None))[0] or {}).get(s) or {}
        src_file = fsa.get("source_file", "")
        src_sha = fsa.get("source_sha256", "")
        binding = (fsa.get("binding_close") if f == "close"
                   else fsa.get("binding_turnover") if f == "turnover"
                   else None)
        base_cand = {
            "gap_id": r["gap_id"], "trade_date": d, "symbol": s,
            "field": f,
            "evidence_class": EVIDENCE_CLASS,
            "source_file": src_file, "source_sha256": src_sha,
            "source_binding": json.dumps(binding, sort_keys=True)
                              if binding else "",
            "verification_status": "RESEARCH_EVIDENCE_PENDING_INDEPENDENT_REVIEW",
            "ca_dependency": "AGENT4_PRICE_BASIS_REVIEW "
                             "(p301 ca_basis=UNRESOLVED_NO_EXDATE_EVIDENCE)",
            "requires": "independent_reviewer_approval_and_release_gate",
            "admitted_records": 0}
        if f == "close" and r["verdict"] == "FLOORSHEET_CORROBORATES_SRIJAN_ONLY":
            cand_rows.append({**base_cand,
                "candidate_value": pub["srijan"],
                "supporting_groups": "G_SRIJAN,G_FS_CLOSE_TAPE_MAXID",
                "dissenting_groups": "G_CHUKUL",
                "floorsheet_close_maxid": r.get("floorsheet_close_maxid"),
                "chukul_close": pub.get("chukul"),
                "srijan_close": pub.get("srijan"),
                "field_semantics": "last-trade price = rate of max-"
                                   "Transact.No contract (empirical 99.4% "
                                   "on corrected closes; chronology "
                                   "unverified per P286)",
                "agent7_flag": "contract_id_max_serial_empirical_"
                               "chronology_unverified",
                "confidence": "SECONDARY_CONSENSUS_FLOORSHEET_TAPE"})
        elif f == "turnover" and r["verdict"] == "ALL_PUBLISHED_MATCH_DEDUP_TURNOVER":
            # all published values agree with dedup floorsheet turnover
            val = pub.get("srijan", pub.get("chukul"))
            groups = ["G_FS_TURNOVER_DEDUP"]
            if "srijan" in pub:
                groups.append("G_SRIJAN")
            if "chukul" in pub:
                groups.append("G_CHUKUL")
            kinds = r.get("dedup_match_kinds") or "{}"
            if isinstance(kinds, str):
                kinds = json.loads(kinds)
            match_kind = ";".join(f"{k}={v}" for k, v in kinds.items())
            cand_rows.append({**base_cand,
                "candidate_value": val,
                "supporting_groups": ",".join(groups),
                "dissenting_groups": "",
                "floorsheet_turnover_dedup": r.get("floorsheet_turnover_dedup"),
                "floorsheet_turnover_all": r.get("floorsheet_turnover_all"),
                "published": json.dumps(pub, sort_keys=True),
                "match_kind": match_kind or "EXACT",
                "field_semantics": "sum(Amount) over unique Transact.No "
                                   "(published turnover convention; dedup "
                                   "derivation, tolerance<=0.05% rel only "
                                   "for rounding noise)",
                "confidence": "SECONDARY_CONSENSUS_FLOORSHEET_TAPE"})

    cand_csv = EV / f"agent6_correction_candidates_{STAMP}.csv"
    cand_fields = ["gap_id", "trade_date", "symbol", "field", "candidate_value",
                   "supporting_groups", "dissenting_groups",
                   "floorsheet_close_maxid", "chukul_close", "srijan_close",
                   "floorsheet_turnover_dedup", "floorsheet_turnover_all",
                   "published", "match_kind", "field_semantics",
                   "agent7_flag", "evidence_class", "source_file",
                   "source_sha256", "source_binding",
                   "verification_status", "ca_dependency",
                   "confidence", "requires", "admitted_records"]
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
        "turnover_match_kind_counts": {
            "exact_only": sum(1 for r in cand_rows
                              if r["field"] == "turnover"
                              and "TOLERANCE" not in (r.get("match_kind") or "")),
            "contains_tolerance": sum(1 for r in cand_rows
                                      if r["field"] == "turnover"
                                      and "TOLERANCE" in (r.get("match_kind") or "")),
        },
        "open_accounting": {
            "total_unresolved_open_fields": 258,
            "blocked_no_verified_chronology": 257,
            "single_published_source": ["P266-OHV-2016-09-04-BARUN "
                                        "(chukul open=399 only; srijan "
                                        "absent — explains the 257-vs-258 "
                                        "reporting difference: 257 "
                                        "chronology-blocked + 1 "
                                        "single-source)"],
            "note": "P313 additionally withheld 2 contested-semantics opens "
                    "(JSLBB/NGPL 2016-09-25) -> 260 open UNRESOLVED there",
        },
        "residual_unresolved": {
            "open": "258 fields — 257 chronology-blocked + 1 single-source "
                    "(BARUN 2016-09-04); official open unavailable "
                    "pre-2025-12; min-ID rate rejected (2.3%)",
            "close": "7 fields — 5 missing floorsheet coverage "
                     "(2016-03-16/21 files absent from kaggle archive), "
                     "2 floorsheet third-values (BARUN 2016-09-04, "
                     "SHINE 2016-12-01)",
            "turnover": "11 fields — floorsheet tape incomplete/thin on "
                        "2015-07-27 (102KB file) & 2016-08-01 clusters + "
                        "NBL 2016-04-28/05-25; srijan retained "
                        "single-source; NLG 2016-09-04 has no published "
                        "turnover at all",
            "txn_count": "1352 — floorsheet-only by nature; no independent "
                         "published trade-count source found",
        },
        "dependency_owners": {
            "agent4": "price-basis/CA compatibility review for all 291 "
                      "candidates (ca_basis unresolved upstream)",
            "agent7": "chronology + close-semantics verification for the "
                      "172 close candidates (agent7_flag per row)",
            "agent5": "turnover dedup evidence package (source_binding "
                      "column: contract IDs, file sha256, dup groups, "
                      "exact-vs-tolerance match_kind)",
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

    # T09: one versioned handoff manifest binding the package
    handoff = {
        "artifact": "agent6_final_handoff",
        "version": "agent6_final_handoff_v1",
        "generated": STAMP,
        "baseline_commit": "dbada5e89b170e6c28726f968fbfa46b34bfc297",
        "supersedes_note": "P313 (Agent-1 PR #39-line) already adopted all "
                           "291 candidates from the v0 package; this v1 "
                           "package adds Decimal-exact recomputation, "
                           "per-candidate source bindings (contract IDs, "
                           "file SHA-256, dup groups), exact-vs-tolerance "
                           "match kinds, pending-verification flags, CA/"
                           "chronology dependency owners, and the "
                           "257-vs-258 open accounting. Candidate set "
                           "unchanged: 172 close + 119 turnover.",
        "candidate_package": cand_csv.name,
        "candidate_package_sha256": sha256_file(cand_csv),
        "evidence_package": out_csv.name,
        "evidence_package_sha256": sha256_file(out_csv),
        "counts": {
            "candidates_total": len(cand_rows),
            "close": sum(1 for r in cand_rows if r["field"] == "close"),
            "turnover": sum(1 for r in cand_rows if r["field"] == "turnover"),
            "immediately_reviewable": "all 291 — evidence complete pending "
                                      "independent review; close rows "
                                      "additionally gated on Agent-7 "
                                      "chronology/semantics verification",
            "blocked": "opens 258 (chronology/official-open), close 7, "
                       "turnover 11, txn_count 1352 (optional)",
        },
        "restrictions": [
            "SECONDARY_CONSENSUS_FLOORSHEET_TAPE — derivation from existing "
            "floorsheet, NOT a new independent acquisition and NOT "
            "exchange-certified",
            "close candidates: chronology unverified (P286) — Agent-7 "
            "verification required before any admission",
            "turnover tolerance matches are rounding-noise agreements, "
            "never exact consensus",
            "no self-approval, no canonical admission, no production "
            "activation",
        ],
        "dependency_owners": summary["dependency_owners"],
        "admitted_records": 0,
        "production_activation": False,
    }
    (EV / "agent6_final_handoff_v1.json").write_text(
        json.dumps(handoff, indent=1))

    vc = Counter(r["verdict"] for r in rows)
    print(f"rows={len(rows)} symbol_dates={len(pairs)} top10={summary['top10_symbol_dates']}")
    print("calibration:", cal)
    print("correction_candidates:", len(cand_rows))
    for k, v in vc.most_common():
        print(f"  {k}: {v}")
    print("wrote", out_csv.name, out_json.name, cand_csv.name)


if __name__ == "__main__":
    main()
