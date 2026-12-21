"""Agent 10 — correction-request ledger v2 (enriched + conflict-safe).

Rebuilds the deduplicated correction-request ledger from all populations
with:

  * every raw proposal preserved (no silent overwrite);
  * conflict quarantine when the same (symbol,date,field) key receives
    differing proposed values (mandatory case A) — both observations kept;
  * confidence upgrade ONLY when proposed values agree (case B);
  * security_id, original values, source hashes and calendar status
    recovered from committed evidence feeds and copied source archives;
  * completeness classification: REVIEW_READY vs INCOMPLETE_EVIDENCE vs
    REFERENCE_ONLY_PRE2015.

Nothing is applied; every request remains PROPOSED_* pending the
release gate.
"""
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
STAMP = "2026-12-02"
SRC = "2026-11-29"

LEDGER_OUT = EVID / f"agent10_correction_request_ledger_v2_{STAMP}.csv"
META_OUT = EVID / f"agent10_correction_request_ledger_v2_{STAMP}.json"

FEED_KINDS = ("exception_ledger", "sharesansar_history", "chukul_history",
              "nepse_official")
FIELD_COL = {"open": "open", "high": "high", "low": "low",
             "close": "close", "volume": "volume"}

REQ_FIELDS = ["security_id", "symbol", "trade_date", "affected_field",
              "original_value", "proposed_value", "price_basis",
              "original_source_hash", "replacement_source_hash",
              "source_row_ref", "source_lineage", "chronology_status",
              "calendar_status", "corporate_action_restrictions",
              "lifecycle_eligibility", "correction_rationale",
              "confidence", "admission_status", "population", "sources",
              "conflict_group", "evidence_completeness"]

_CONF_ORDER = {"LOW_SAME_LINEAGE": 0, "MEDIUM_FLOORSHEET_PROXY": 1,
               "MEDIUM_SINGLE_INDEPENDENT": 2, "MEDIUM_OFFICIAL_HLC_ONLY": 3,
               "VERIFIED_FIELD_LEVEL": 4, "HIGH_TWO_SOURCE_AGREE": 5,
               "HIGH_OFFICIAL_PRIMARY": 6}


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _scope(date):
    return ("in_scope_2015plus" if date >= "2015-01-01"
            else "pre_2015_reference")


def _chronology(date):
    return "session_verified" if date >= "2015-01-01" else "pre_2015_reference"


def load_feeds():
    """(symbol,date) -> (row, feed_name, feed_sha256) across candidate feeds."""
    idx = defaultdict(list)
    hashes = {}
    for kind in FEED_KINDS:
        p = EVID / f"admission_candidates_{kind}_{SRC}.csv"
        if not p.exists():
            continue
        h = sha256_file(p)
        hashes[kind] = h
        with p.open() as f:
            for r in csv.DictReader(f):
                idx[(r["symbol"], r["trade_date"])].append(
                    (r, kind, h))
    # deterministic order: exception first, then others
    for k in idx:
        idx[k].sort(key=lambda t: FEED_KINDS.index(t[1]))
    return idx, hashes


def load_sessions():
    out = {}
    with (EVID / f"admission_evidence_sessions_{SRC}.csv").open() as f:
        for r in csv.DictReader(f):
            d = r.get("trade_date") or r.get("date") or ""
            s = r.get("status") or r.get("session_status") or ""
            if d:
                out[d] = s
    return out


def collect_proposals():
    """Return list of raw proposal dicts (one per source observation)."""
    props = []

    def add(symbol, date, field, orig, prop, basis, o_hash, r_hash,
            row_ref, lineage, chron, scope, rationale, conf, pop):
        props.append(dict(security_id="", symbol=symbol, trade_date=date,
                          affected_field=field, original_value=orig,
                          proposed_value=prop, price_basis=basis,
                          original_source_hash=o_hash,
                          replacement_source_hash=r_hash,
                          source_row_ref=row_ref, source_lineage=lineage,
                          chronology_status=chron, calendar_status="",
                          corporate_action_restrictions="none_known",
                          lifecycle_eligibility=scope,
                          correction_rationale=rationale, confidence=conf,
                          admission_status="PROPOSED_REPAIR_PENDING_RELEASE_GATE",
                          population=pop, sources=[pop], conflict_group="",
                          evidence_completeness=""))

    # 1. official-confirmed ATO open repairs (571)
    for r in csv.DictReader((EVID / f"open_field_repair_archive_{SRC}.csv").open()):
        add(r["symbol"], r["date"], "open", r["archive_open"],
            r["proposed_open"], r["price_basis"], "", r["response_sha256"],
            f"{r['source_set']}:{r['symbol']}:{r['date']}",
            "NEPSE_OFFICIAL_PRICE_VOLUME_HISTORY",
            "session_verified", _scope(r["date"]),
            f"ATO open-carry: archive open={r['archive_open']} vs official "
            f"open={r['official_open']} (prev close {r['official_prev_close']})",
            "HIGH_OFFICIAL_PRIMARY", "open_field_repair_archive")

    # 2. ShareHub ledger high<low corruption repairs (35 field-rows)
    d = json.loads((EVID / f"revalidated221_ledger_corruption_sharehub_repairs_{SRC}.json").read_text())
    for r in d["repair_candidates"]:
        lo, lh, ll, lc = r["ledger_ohlc"]
        so, shh, sl, sc = r["sharehub_ohlc"]
        for f, orig, prop in (("open", lo, so), ("high", lh, shh),
                              ("low", ll, sl), ("close", lc, sc)):
            if abs(orig - prop) > 0.51:
                add(r["symbol"], r["date"], f, str(orig), str(prop),
                    "unadjusted", "", "", 
                    f"sharehub_price_history/{r['symbol']}_all.json#{r['date']}",
                    "SHAREHUB_PRICE_HISTORY", _chronology(r["date"]),
                    _scope(r["date"]),
                    "ledger high<low invalid geometry; ShareHub independent "
                    "publisher supplies plausible field",
                    "MEDIUM_SINGLE_INDEPENDENT", "revalidated221_sharehub")

    # 3. exception-ledger anomaly repairs
    for r in csv.DictReader((EVID / f"ledger_anomaly_repair_candidates_{SRC}.csv").open()):
        lo = r["ledger_ohlc"].split("/")
        po = r["proposed_ohlc"].split("/")
        for i, f in enumerate(("open", "high", "low", "close")):
            if lo[i] != po[i]:
                add(r["symbol"], r["trade_date"], f, lo[i], po[i],
                    "unadjusted", "", "",
                    f"{r['archive_source']}:{r['symbol']}:{r['trade_date']}",
                    "FLOORSHEET_PROXY", _chronology(r["trade_date"]),
                    _scope(r["trade_date"]),
                    f"ledger anomaly: fields_differing={r['fields_differing']} "
                    f"vs floorsheet_hl={r['floorsheet_hl']}",
                    "MEDIUM_FLOORSHEET_PROXY", "ledger_anomaly_repair")

    # 4. SYPNL close suspect (single shared request)
    add("SYPNL", "2026-01-14", "close", "1383.0", "1385.0", "raw", "", "",
        "official_daily_security_prices/2026-01-14-response-body.bin#SYPNL",
        "NEPSE_OFFICIAL_DAILY_SECURITY_PRICES+FLOORSHEET_AGREE",
        "session_verified", "in_scope_2015plus",
        "OHLCV volume identical; only archive close differs by 2 NPR; "
        "official+floorsheet agree on 1385",
        "HIGH_TWO_SOURCE_AGREE", "sypnl_close_suspect")

    # 5. official-confirmed open diffs (revalidated232)
    for r in csv.DictReader((EVID / f"revalidated232_inwindow_official_adjudication_{SRC}.csv").open()):
        add(r["symbol"], r["date"], "open", r["ledger_open"],
            r["official_open"], "unadjusted", "", "",
            f"daily-security-prices#{r['symbol']}:{r['date']}",
            "NEPSE_OFFICIAL_DAILY_SECURITY_PRICES", "session_verified",
            "in_scope_2015plus",
            "official confirms H/L/C; open diff consistent with ATO "
            "open-carry hypothesis",
            "MEDIUM_OFFICIAL_HLC_ONLY", "revalidated232_official")

    # 6. FAIL-72 verified field candidates
    fail72_res = {(r["symbol"], r["trading_date"]): r for r in csv.DictReader(
        (EVID / f"final_72_resolution_2026-11-29/final_72_resolution.csv").open())}
    for r in csv.DictReader((EVID / f"final_72_resolution_2026-11-29/verified_field_candidates.csv").open()):
        res = fail72_res.get((r["symbol"], r["trading_date"]), {})
        add(r["symbol"], r["trading_date"], r["field"], "", r["value"],
            r["price_basis"], "", "",
            f"final_72_resolution#{r['symbol']}:{r['trading_date']}",
            r["source_group"].upper(), _chronology(r["trading_date"]),
            _scope(r["trading_date"]),
            f"FAIL-72 verified field candidate; supporting_sources="
            f"{res.get('supporting_sources', '')}",
            "VERIFIED_FIELD_LEVEL", "fail72_verified_fields")

    # 7. chukul-lineage ATO open proposals (565)
    for r in csv.DictReader((EVID / f"ato_repair_candidates_chukul_{SRC}.csv").open()):
        add(r["symbol"], r["date"], "open", r["ledger_open"],
            r["proposed_open"], "unadjusted", "", "",
            f"chukul:{r['symbol']}:{r['date']}",
            "CHUKUL_HISTORYDATA_NPT_CORRECTED", _chronology(r["date"]),
            _scope(r["date"]),
            f"ATO open proposal vs chukul (ledger_open={r['ledger_open']} "
            f"chukul_open={r['chukul_open']} proposed={r['proposed_open']})",
            "LOW_SAME_LINEAGE", "ato_repair_candidates_chukul")

    return props


def resolve_replacement_hash(row):
    """Return (hash_or_empty, resolved_ref_or_empty)."""
    if row["replacement_source_hash"]:
        return row["replacement_source_hash"], ""
    sym, date = row["symbol"], row["trade_date"]
    lin = row["source_lineage"]
    refs = []
    if "SHAREHUB" in lin:
        p = EVID / "sharehub_price_history" / f"{sym}_all.json"
        if p.exists():
            return sha256_file(p), str(p.relative_to(ROOT))
    if "CHUKUL" in lin:
        p = ROOT / "data/staging/chukul_historydata" / f"{sym}.json"
        if p.exists():
            return sha256_file(p), str(p)
    if "FLOORSHEET_PROXY" in lin or "FLOORSHEET" in lin:
        # ledger_anomaly: floorsheet-derived proposal; resolve session file
        y, m, dd = date[:4], date[5:7], date[8:10]
        for base in ("kaggle_floorsheet/NEPSE_data",
                     "hf_floorsheet",
                     "nepse_floorsheet_monthly"):
            cand = list((ROOT / "data/staging" / base).glob(
                f"**/*{y}_{m}_{dd}*")) or list(
                (ROOT / "data/staging" / base).glob(f"**/{date}*"))
            if cand:
                return sha256_file(cand[0]), str(cand[0])
    if "DAILY_SECURITY_PRICES" in lin:
        for p in (EVID / "official_daily_security_prices").glob(
                f"{date}-response-body.bin"):
            return sha256_file(p), str(p.relative_to(ROOT))
    if "independent_pair_or_floorsheet" in row.get("correction_rationale", "").lower() or True:
        pass
    return "", ""


def resolve_fail72_hash(row):
    """FAIL-72 rows: hash supporting source artifacts named in resolution."""
    # supporting_sources stored in rationale; re-derive from resolution csv
    return "", ""


def main():
    feed_idx, feed_hashes = load_feeds()
    sessions = load_sessions()
    props = collect_proposals()

    # FAIL-72 supporting sources map for replacement hash resolution
    fail72_res = {(r["symbol"], r["trading_date"]): r for r in csv.DictReader(
        (EVID / "final_72_resolution_2026-11-29/final_72_resolution.csv").open())}

    # group proposals by key; detect conflicts on proposed_value
    groups = defaultdict(list)
    for p in props:
        groups[(p["symbol"], p["trade_date"], p["affected_field"])].append(p)

    out_rows = []
    n_conflict = 0

    def _num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    for key, plist in groups.items():
        # numeric-aware comparison: '338' and '338.0' are the same value
        distinct = set()
        for p in plist:
            n = _num(p["proposed_value"])
            distinct.add(round(n, 6) if n is not None else p["proposed_value"])
        if len(distinct) > 1:
            n_conflict += 1
            # conflict quarantine: preserve every observation
            for p in plist:
                q = dict(p)
                q["conflict_group"] = f"CONFLICT_{key[0]}_{key[1]}_{key[2]}"
                q["admission_status"] = "CONFLICT_QUARANTINE"
                q["evidence_completeness"] = "CONFLICTING_PROPOSALS"
                out_rows.append(q)
            continue
        # agreed value -> merge
        merged = dict(plist[0])
        merged["sources"] = sorted({p["population"] for p in plist})
        merged["correction_rationale"] = " | ".join(
            sorted({p["correction_rationale"] for p in plist}))[:2000]
        merged["confidence"] = max(plist, key=lambda p: _CONF_ORDER.get(
            p["confidence"], 0))["confidence"]
        if merged["replacement_source_hash"] == "":
            # prefer a population that carries a hash
            for p in sorted(plist, key=lambda x: _CONF_ORDER.get(
                    x["confidence"], 0), reverse=True):
                if p["replacement_source_hash"]:
                    merged["replacement_source_hash"] = \
                        p["replacement_source_hash"]
                    break
        merged["population"] = "+".join(merged["sources"])
        out_rows.append(merged)

    # enrichment pass
    for r in out_rows:
        key2 = (r["symbol"], r["trade_date"])
        hits = feed_idx.get(key2, [])
        if hits:
            # prefer the first feed row that actually carries the field
            want = FIELD_COL.get(r["affected_field"], r["affected_field"])
            chosen = hits[0]
            for cand in hits:
                if cand[0].get(want):
                    chosen = cand
                    break
            row, feed_name, feed_sha = chosen
            if not r["security_id"]:
                r["security_id"] = row.get("security_id", "")
            if not r["original_value"]:
                r["original_value"] = row.get(want, "")
            if not r["original_source_hash"]:
                r["original_source_hash"] = feed_sha
            if "feed:" not in r["source_row_ref"]:
                r["source_row_ref"] += f"|orig_feed:{feed_name}"
        r["calendar_status"] = sessions.get(r["trade_date"], "NOT_IN_CALENDAR")
        # replacement hash resolution
        if not r["replacement_source_hash"] and \
                r["admission_status"] == "PROPOSED_REPAIR_PENDING_RELEASE_GATE":
            h, ref = resolve_replacement_hash(r)
            if h:
                r["replacement_source_hash"] = h
                if ref:
                    r["source_row_ref"] += f"|repl:{ref}"
        # FAIL-72 rows: resolve via supporting_sources
        if r["population"].startswith("fail72") or \
                "fail72_verified_fields" in r["sources"]:
            res = fail72_res.get((r["symbol"], r["trade_date"]))
            if res and res.get("supporting_sources"):
                srcs = res["supporting_sources"].split(";")
                hashes = []
                ok = True
                for s in srcs:
                    s = s.strip()
                    p = None
                    if s == "chukul":
                        p = ROOT / "data/staging/chukul_historydata" / \
                            f"{r['symbol']}.json"
                    elif s == "sharehub_price_history":
                        p = EVID / "sharehub_price_history" / \
                            f"{r['symbol']}_all.json"
                    elif s == "merolagani_unadjusted":
                        cands = list((EVID / "merolagani_unadjusted").glob(
                            f"{r['symbol']}_adj*.json"))
                        p = cands[0] if cands else None
                        hashes = [sha256_file(c) for c in cands]
                    elif s == "KAGGLE_FLOORSHEET_ARCHIVE":
                        y, m, dd = r["trade_date"][:4], \
                            r["trade_date"][5:7], r["trade_date"][8:10]
                        cands = list((ROOT / "data/staging/kaggle_floorsheet/"
                                      "NEPSE_data").glob(
                            f"{y}/{y}_{m}_{dd}_floorsheet.csv"))
                        p = cands[0] if cands else None
                    if s == "merolagani_unadjusted":
                        continue
                    if p and p.exists():
                        hashes.append(sha256_file(p))
                    else:
                        ok = False
                if hashes:
                    r["replacement_source_hash"] = hashes[0]
                    r["source_row_ref"] += "|repl_support:" + ";".join(srcs)
                if not ok:
                    r["correction_rationale"] += " | UNRESOLVED_SUPPORTING_SOURCE"

        # completeness
        complete = all([r["security_id"], r["original_value"],
                        r["original_source_hash"],
                        r["replacement_source_hash"],
                        r["calendar_status"] in (
                            "VERIFIED_OPEN", "VERIFIED_EXCEPTIONAL_OPEN")])
        if r["admission_status"] == "CONFLICT_QUARANTINE":
            r["evidence_completeness"] = "CONFLICTING_PROPOSALS"
        elif r["lifecycle_eligibility"] == "pre_2015_reference":
            r["evidence_completeness"] = "REFERENCE_ONLY_PRE2015"
        elif complete:
            r["evidence_completeness"] = "REVIEW_READY"
        else:
            r["evidence_completeness"] = "INCOMPLETE_EVIDENCE"

    # write
    with LEDGER_OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=REQ_FIELDS)
        w.writeheader()
        for r in sorted(out_rows, key=lambda x: (x["symbol"], x["trade_date"],
                                                 x["affected_field"])):
            w.writerow(r)

    meta = {
        "artifact": f"agent10_correction_request_ledger_v2_{STAMP}",
        "requests": len(out_rows),
        "raw_proposals": len(props),
        "conflict_quarantined_keys": n_conflict,
        "conflict_rows": sum(1 for r in out_rows
                             if r["admission_status"] == "CONFLICT_QUARANTINE"),
        "by_completeness": dict(Counter(r["evidence_completeness"]
                                        for r in out_rows)),
        "by_population": dict(Counter(r["population"] for r in out_rows)),
        "by_confidence": dict(Counter(r["confidence"] for r in out_rows)),
        "missing": {k: sum(1 for r in out_rows if not r[k])
                    for k in ("security_id", "original_value",
                              "original_source_hash",
                              "replacement_source_hash")},
        "pre_2015": sum(1 for r in out_rows
                        if r["lifecycle_eligibility"] == "pre_2015_reference"),
        "gates": "all PROPOSED_* or CONFLICT_QUARANTINE; admitted_records=0",
    }
    META_OUT.write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
