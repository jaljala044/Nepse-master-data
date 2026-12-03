#!/usr/bin/env python3
"""AGENT 10 — independent correction-ledger integrity audit (round 4 T04).

Re-verifies, from source bytes rather than stored labels:

  1. Every original_source_hash / original_value binding (recomputed via
     agent10_ledger_v3_enrich.raw_original — same raw resolvers, re-run).
  2. Every replacement_source_hash (recomputed via verify_replacement)
     AND the claimed proposed_value extracted from the bound artifact
     and Decimal-compared — a matching file hash alone is NOT accepted
     as proof the financial value exists in the correct source row.
  3. Disposition reconciliation vs agent10_downstream_execution_v3.
  4. nsfilter2 artifact hash spot-verification vs its manifest.

Output: evidence/agent10_integrity_audit_2026-12-03.json
Read-only with respect to canonical data; writes one evidence artifact.
"""
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent10_ledger_v3_enrich as ENR  # noqa: E402
import agent10_downstream_consumer_v3 as CON  # noqa: E402

EVID = ROOT / "evidence"
STAMP = "2026-12-03"
OUT = EVID / f"agent10_integrity_audit_v5_{STAMP}.json"
LEDGER = EVID / "agent10_correction_request_ledger_v5_2026-12-03.csv"

FIELD_MAP_BAR = {"open": "o", "high": "h", "low": "l", "close": "c",
                 "volume": "vol"}
OFFICIAL_MAP = {"open": "openPrice", "high": "highPrice",
                "low": "lowPrice", "close": "closePrice",
                "volume": "totalTradedQuantity",
                "turnover": "totalTradedValue"}
SHAREHUB_MAP = {"open": "open", "high": "high", "low": "low",
                "close": "close", "volume": "volume",
                "turnover": "turnover"}


def D(v):
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None
    return None if d.is_nan() or d.is_infinite() else d


def _chukul_row(path, symbol, date):
    doc = json.loads(path.read_text())
    lut = {}
    for i in range(len(doc["t"])):
        dd = (datetime.fromtimestamp(doc["t"][i], tz=timezone.utc)
              + timedelta(days=1)).date().isoformat()
        lut[dd] = {k: doc[k][i] for k in ("o", "h", "l", "c", "v", "vol")
                   if k in doc}
    return lut.get(date)


def _ss_row(path, symbol, date):
    doc = json.loads(path.read_text())
    idx = {c: i for i, c in enumerate(doc["cols"])}
    for row in doc["rows"]:
        if row[idx["d"]] == date:
            return {c: row[idx[c]] for c in doc["cols"]}
    return None


def _floorsheet_agg(path, symbol, date):
    """Aggregate txn-level floorsheet rows for symbol/date.
    OHLC follows transaction sequence (Transact. No.), not file order:
    open=first rate, close=last rate, high=max, low=min."""
    qty = amt = 0
    rates = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f)
                if r.get("Symbol", "").strip() == symbol]
    try:
        rows.sort(key=lambda r: int(r.get("Transact. No.") or 0))
    except (TypeError, ValueError):
        pass
    for r in rows:
        try:
            q = Decimal(str(r["Quantity"]))
            a = Decimal(str(r["Amount"]))
            rate = Decimal(str(r["Rate"]))
        except (InvalidOperation, ValueError, KeyError):
            continue
        qty += q
        amt += a
        rates.append(rate)
    if qty == 0 and amt == 0:
        return None
    return {"volume": qty, "turnover": amt,
            "open": rates[0] if rates else None,
            "high": max(rates) if rates else None,
            "low": min(rates) if rates else None,
            "close": rates[-1] if rates else None}


def _official_row(path, symbol, date):
    doc = json.loads(path.read_bytes())
    for r in doc.get("content", []):
        if r.get("symbol") == symbol and \
                str(r.get("businessDate", ""))[:10] == date:
            return r
    return None


def extract_value(path: Path, symbol, date, field):
    """Extract `field` for symbol/date from a bound artifact.
    Returns (Decimal|None, note)."""
    name = path.name
    try:
        if "floorsheet" in str(path) and path.suffix == ".csv":
            agg = _floorsheet_agg(path, symbol, date)
            if agg is None:
                return None, "no_symbol_rows"
            return D(agg.get(field)), "floorsheet_agg"
        if "chukul_historydata" in str(path):
            row = _chukul_row(path, symbol, date)
            if row is None:
                return None, "no_row"
            col = FIELD_MAP_BAR.get(field)
            if col is None or col not in row:
                return None, "field_not_in_source"
            return D(row[col]), "chukul_bar"
        if "sharesansar_history" in str(path):
            row = _ss_row(path, symbol, date)
            if row is None:
                return None, "no_row"
            col = {"open": "o", "high": "h", "low": "l", "close": "c",
                   "volume": "vol", "turnover": "to"}.get(field)
            if col is None or col not in row:
                return None, "field_not_in_source"
            return D(row[col]), "sharesansar_bar"
        if "merolagani" in str(path):
            doc = json.loads(path.read_text())
            lut = {}
            for i in range(len(doc["t"])):
                # merolagani stamps are ~05:45 UTC = same-day NPT;
                # trading date is the UTC date (NOT chukul's +1)
                dd = datetime.fromtimestamp(
                    doc["t"][i], tz=timezone.utc).date().isoformat()
                lut[dd] = {k: doc[k][i] for k in doc
                           if isinstance(doc[k], list)}
            row = lut.get(date)
            if row is None:
                return None, "no_row"
            col = {"open": "o", "high": "h", "low": "l", "close": "c",
                   "volume": "v"}.get(field)
            if col is None or col not in row:
                return None, "field_not_in_source"
            return D(row[col]), "merolagani_bar"
        if "response-body" in name or "sharehub" in str(path):
            if "sharehub" in str(path):
                doc = json.loads(path.read_text())
                for r in doc:
                    if r.get("symbol") == symbol and \
                            str(r.get("date", ""))[:10] == date:
                        col = SHAREHUB_MAP.get(field)
                        return (D(r.get(col)) if col else None,
                                "sharehub_row")
                return None, "no_row"
            row = _official_row(path, symbol, date)
            if row is None:
                return None, "no_row"
            col = OFFICIAL_MAP.get(field)
            if col is None:
                return None, "field_not_in_source"
            return D(row.get(col)), "official_row"
        if path.name == "ohlcv_exception_recovery_ledger_2026-11-28.csv":
            with path.open(newline="", encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    if r["symbol"] == symbol and r["date"] == date:
                        return D(r.get(field)), "exception_ledger"
            return None, "no_row"
    except Exception as e:  # noqa: BLE001 - record, don't crash audit
        return None, f"extract_error:{type(e).__name__}"
    return None, "unhandled_artifact_type"


def _candidate_paths(row):
    """Light mirror of ENR.verify_replacement candidate collection,
    returning all existing candidate paths."""
    cands = []
    for part in row["source_row_ref"].split("|"):
        if part.startswith("repl:"):
            ref = part[5:]
            cands.append(Path(ref) if ref.startswith("/")
                         else EVID / ref.split("#")[0])
            if not ref.startswith("/"):
                cands.append(ROOT / "data/staging" / ref.split("#")[0])
    sym = row["symbol"]
    if "SHAREHUB" in row["source_lineage"]:
        cands.append(EVID / "sharehub_price_history" / f"{sym}_all.json")
    if "CHUKUL" in row["source_lineage"]:
        cands.append(ROOT / "data/staging/chukul_historydata"
                     / f"{sym}.json")
    for part in row["source_row_ref"].split("|"):
        if part.startswith("repl_support:"):
            for s in part.split(":", 1)[1].split(";"):
                s = s.strip()
                d = row["trade_date"]
                y, m, dd = d[:4], d[5:7], d[8:10]
                if s == "chukul":
                    cands.append(ROOT / "data/staging/chukul_historydata"
                                 / f"{sym}.json")
                elif s == "sharehub_price_history":
                    cands.append(EVID / "sharehub_price_history"
                                 / f"{sym}_all.json")
                elif s == "merolagani_unadjusted":
                    cands += list((EVID / "merolagani_unadjusted").glob(
                        f"{sym}_adj*.json"))
                elif s == "KAGGLE_FLOORSHEET_ARCHIVE":
                    cands += list((ROOT / "data/staging/kaggle_floorsheet/"
                                   "NEPSE_data").glob(
                        f"{y}/{y}_{m}_{dd}_floorsheet.csv"))
    if "OFFICIAL" in row["source_lineage"] or \
            row["population"].startswith("open_field_repair"):
        d = row["trade_date"]
        for sub in ("price-volume-history", "daily-security-prices"):
            cands += list(ENR.SCANNER_RAW.glob(
                f"{sub}/*/{d}-response-body.bin"))
    existing = []
    seen = set()
    for p in cands:
        try:
            if p.exists() and p not in seen:
                seen.add(p)
                existing.append(p)
        except OSError:
            continue
    return existing


def audit_replacement(row, raw):
    """Re-run hash verification; on VERIFIED_BYTES extract the proposed
    value. Primary = hash-bound artifact; supporting = other candidate
    artifacts. A value found only in a supporting artifact is reported
    separately (binding imprecision), not silently accepted."""
    ok, detail = ENR.verify_replacement(row)
    if ok is not True:
        return ok, detail, None, None
    bound = Path(detail)
    val, how = extract_value(bound, row["symbol"], row["trade_date"],
                             row["affected_field"])
    prop = D(row["proposed_value"])
    if val is not None and prop is not None and val == prop:
        return True, str(bound), "VALUE_MATCH", how
    # value absent/mismatched in bound artifact -> check supporting
    # candidates before declaring a defect
    support_hits = []
    for p in _candidate_paths(row):
        if p == bound:
            continue
        v2, how2 = extract_value(p, row["symbol"], row["trade_date"],
                                 row["affected_field"])
        if v2 is not None and prop is not None and v2 == prop:
            support_hits.append(str(p))
    if support_hits:
        return True, str(bound), "VALUE_IN_SUPPORTING_SOURCE", \
            ";".join(support_hits[:3])
    if val is None:
        return True, str(bound), "VALUE_NOT_EXTRACTABLE", how
    if prop is None:
        return True, str(bound), "PROPOSED_NONNUMERIC", how
    return True, str(bound), "VALUE_MISMATCH", how


def main():
    rows = list(csv.DictReader(LEDGER.open()))
    raw = ENR.RawSources()
    stats = Counter()
    value_stats = Counter()
    orig_hash_bad = []
    repl_bad = []
    value_mismatch = []
    for r in rows:
        feed = ENR.orig_feed(r)
        val, ohash, oref, over = ENR.raw_original(
            raw, feed, r["symbol"], r["trade_date"], r["affected_field"])
        if over:
            if r["original_source_hash"] != ohash:
                orig_hash_bad.append((r["symbol"], r["trade_date"],
                                      r["affected_field"]))
            rv = D(r["original_value"])
            ev = D(val)
            if rv is not None and ev is not None and rv != ev:
                orig_hash_bad.append((r["symbol"], r["trade_date"],
                                      r["affected_field"], "VALUE"))
        else:
            stats["original_unresolved"] += 1
        ok, detail, vstatus, how = audit_replacement(r, raw)
        if ok is not True:
            repl_bad.append((r["symbol"], r["trade_date"],
                             r["affected_field"], ok))
            stats[f"replacement_{ok}"] += 1
        else:
            stats["replacement_verified_bytes"] += 1
            value_stats[vstatus] += 1
            if vstatus == "VALUE_MISMATCH":
                value_mismatch.append({
                    "symbol": r["symbol"], "date": r["trade_date"],
                    "field": r["affected_field"],
                    "proposed": r["proposed_value"],
                    "artifact": detail, "extractor": how})

    # disposition reconciliation vs consumer v3 output
    disp = json.loads(
        (EVID / "agent10_downstream_execution_v5_2026-12-03.json")
        .read_text())
    completeness = Counter(r["evidence_completeness"] for r in rows)

    report = {
        "artifact": f"agent10_integrity_audit_v5_{STAMP}",
        "ledger": LEDGER.name,
        "requests": len(rows),
        "original_binding": {
            "verified_raw": sum(1 for r in rows
                                if r["original_source_kind"]
                                == "RAW_ARTIFACT"),
            "hash_or_value_mismatches": orig_hash_bad,
            "unresolved": stats["original_unresolved"],
        },
        "replacement_binding": {
            "verified_bytes": stats["replacement_verified_bytes"],
            "failures": repl_bad,
            "value_extraction": dict(value_stats),
            "value_mismatches": value_mismatch,
        },
        "ledger_completeness": dict(completeness),
        "consumer_v3_dispositions": disp["dispositions"],
        "disposition_reconciliation": {
            "match": (completeness.get("REVIEW_READY", 0)
                      == disp["dispositions"].get(
                          "STAGED_PENDING_APPROVAL", 0)
                      + disp["dispositions"].get(
                          "REJECT_INVALID_GEOMETRY", 0)
                      + disp["dispositions"].get(
                          "REJECT_INVALID_VALUE", 0)
                      + disp["dispositions"].get(
                          "CONFLICT_QUARANTINE", 0)
                      + disp["dispositions"].get(
                          "HOLD_UNKNOWN_SESSION", 0)),
            "note": ("REVIEW_READY is a superset of staged: geometry/"
                     "value/session rejections are REVIEW_READY "
                     "evidence-wise but gated downstream"),
        },
        "admitted_records": 0,
        "research_only": True,
    }
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps({k: v for k, v in report.items()
                      if k != "replacement_binding"}, indent=1)[:1500])
    print(json.dumps(report["replacement_binding"], indent=1)[:1500])


if __name__ == "__main__":
    main()
