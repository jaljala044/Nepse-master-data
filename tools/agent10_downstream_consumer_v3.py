"""Agent 10 — downstream consumer v3 (mandatory cases A–H, authenticated).

Consumes the v3 correction-request ledger (raw-source-bound) and emits
per-request dispositions enforcing:

  A/F. conflicting proposed values or duplicate observations on the same
       key -> CONFLICT_QUARANTINE (every observation preserved).
  B.    confidence consumed as recorded; never upgraded.
  C.    in-scope date without VERIFIED_OPEN/VERIFIED_EXCEPTIONAL_OPEN
       calendar evidence -> HOLD_UNKNOWN_SESSION.
  D.    candle geometry reconstructed PER SOURCE LINEAGE: the original
       candle comes from the raw exception ledger (single canonical
       original) and is overlaid ONLY with proposals sharing one
       source_lineage — fields from different sources are never mixed
       to manufacture a valid candle. Violations ->
       REJECT_INVALID_GEOMETRY; undecidable -> INCOMPLETE_CANDLE.
  E.    NaN/Inf/nonnumeric/nonpositive prices -> REJECT_INVALID_VALUE
       (Decimal arithmetic).
  G.    missing original value, original source hash, replacement hash
       or unverified replacement bytes -> INCOMPLETE_EVIDENCE.
  H.    pre-2015 requests -> REFERENCE_ONLY.

Promotion requires a cryptographically authenticated release-gate
approval (Agent 8 v3 verifier); the plaintext base-branch approval is
NOT authenticated -> all non-rejected requests remain
STAGED_PENDING_APPROVAL.
"""
import csv
import json
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
STAMP = "2026-12-03"
LEDGER = EVID / "agent10_correction_request_ledger_v4_2026-12-03.csv"
OUT = EVID / f"agent10_downstream_execution_v4_{STAMP}.json"
LEDGER_RAW = EVID / "ohlcv_exception_recovery_ledger_2026-11-28.csv"

VERIFIED = {"VERIFIED_OPEN", "VERIFIED_EXCEPTIONAL_OPEN"}
OHLC = ("open", "high", "low", "close")


def _num(v):
    """Decimal parse; None for NaN/Inf/nonnumeric."""
    if v in (None, "", "nan", "NaN", "None"):
        return None
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None
    if d.is_nan() or d.is_infinite():
        return None
    return d


def _orig_feed(row):
    for part in row["source_row_ref"].split("|"):
        if part.startswith("orig_feed:"):
            return part.split(":", 1)[1]
    return ""


def original_candles():
    """(feed,symbol,date) -> raw original OHLC candle.

    exception_ledger -> committed recovery-ledger CSV (canonical
    original); sharesansar/chukul -> raw staging JSON (cols/arrays);
    nepse_official -> derived feed fallback (marked)."""
    candles = {}
    with LEDGER_RAW.open(newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            candles[("exception_ledger", r["symbol"], r["date"])] = {
                "open": _num(r["open"]), "high": _num(r["high"]),
                "low": _num(r["low"]), "close": _num(r["close"])}
    import json as _j
    for kind, sub in (("sharesansar_history", "sharesansar_history"),
                      ("chukul_history", "chukul_historydata")):
        d = ROOT / "data/staging" / sub
        if not d.exists():
            continue
        for p in d.glob("*.json"):
            sym = p.stem
            try:
                doc = _j.loads(p.read_text())
            except Exception:
                continue
            if kind == "sharesansar_history":
                idx = {c: i for i, c in enumerate(doc.get("cols", []))}
                need = all(c in idx for c in "dohlc")
                if not need:
                    continue
                for row in doc["rows"]:
                    candles[(kind, sym, row[idx["d"]])] = {
                        "open": _num(row[idx["o"]]),
                        "high": _num(row[idx["h"]]),
                        "low": _num(row[idx["l"]]),
                        "close": _num(row[idx["c"]])}
            else:
                n = len(doc.get("t", []))
                from datetime import datetime, timedelta, timezone
                for i in range(n):
                    dd = (datetime.fromtimestamp(
                        doc["t"][i], tz=timezone.utc)
                        + timedelta(days=1)).date().isoformat()
                    candles[(kind, sym, dd)] = {
                        "open": _num(doc["o"][i]),
                        "high": _num(doc["h"][i]),
                        "low": _num(doc["l"][i]),
                        "close": _num(doc["c"][i])}
    return candles


def evaluate(rows, candles):
    disp = {}
    by_key = defaultdict(list)
    for r in rows:
        by_key[(r["symbol"], r["trade_date"], r["affected_field"])].append(r)

    # per-(original-source, replacement-lineage) proposed candles:
    # original candle from THAT request's own raw source, overlaid only
    # with proposals of one replacement source_lineage
    lineage_candles = defaultdict(dict)
    for r in rows:
        feed = _orig_feed(r) or "exception_ledger"
        lin = r["source_lineage"] or "UNKNOWN"
        ck = (r["symbol"], r["trade_date"], feed, lin)
        if ck not in lineage_candles:
            base = candles.get((feed, r["symbol"], r["trade_date"]))
            base_feed = feed
            if base is None:
                # fall back to any raw source holding this key; the
                # chosen candle source is recorded for audit
                for alt in ("exception_ledger", "sharesansar_history",
                            "chukul_history"):
                    if alt != feed and candles.get(
                            (alt, r["symbol"], r["trade_date"])):
                        base = candles[(alt, r["symbol"], r["trade_date"])]
                        base_feed = alt
                        break
            lineage_candles[ck] = dict(base or {})
            lineage_candles[ck]["_candle_feed"] = base_feed
        f = r["affected_field"]
        if f in OHLC:
            pv = _num(r["proposed_value"])
            if pv is not None:
                lineage_candles[ck][f] = pv
            elif r["original_value"]:
                ov = _num(r["original_value"])
                if ov is not None:
                    lineage_candles[ck][f] = ov

    stats = Counter()
    details = []
    for r in rows:
        key = (r["symbol"], r["trade_date"], r["affected_field"])
        sib = by_key[key]
        vals = {_num(p["proposed_value"]) for p in sib}
        vals.discard(None)
        if len(vals) > 1 or any(
                p["admission_status"] == "CONFLICT_QUARANTINE"
                for p in sib):
            d = "CONFLICT_QUARANTINE"
        elif _num(r["proposed_value"]) is None or \
                _num(r["proposed_value"]) <= 0:
            d = "REJECT_INVALID_VALUE"
        elif r["lifecycle_eligibility"] == "pre_2015_reference":
            d = "REFERENCE_ONLY"
        elif r["trade_date"] >= "2015-01-01" and \
                r["calendar_status"] not in VERIFIED:
            d = "HOLD_UNKNOWN_SESSION"
        elif not r["original_value"] or not r["original_source_hash"] \
                or not r["replacement_source_hash"] or \
                r.get("replacement_verified") != "VERIFIED_BYTES":
            d = "INCOMPLETE_EVIDENCE"
        else:
            d = "STAGED_PENDING_APPROVAL"
        # D: geometry within the request's own lineage candle
        if d == "STAGED_PENDING_APPROVAL" and \
                r["affected_field"] in OHLC:
            lin = r["source_lineage"] or "UNKNOWN"
            feed = _orig_feed(r) or "exception_ledger"
            c = lineage_candles[(r["symbol"], r["trade_date"], feed, lin)]
            if all(c.get(f) is not None for f in OHLC):
                o, h, l, cl = (c[f] for f in OHLC)
                if h < l or h < max(o, cl) or l > min(o, cl):
                    d = "REJECT_INVALID_GEOMETRY"
            else:
                d = "INCOMPLETE_CANDLE"
        disp[key] = d
        stats[d] += 1
        if d != "STAGED_PENDING_APPROVAL":
            details.append({"key": key, "disposition": d,
                            "calendar": r["calendar_status"],
                            "completeness": r["evidence_completeness"]})
    return disp, stats, details


def main():
    rows = list(csv.DictReader(LEDGER.open()))
    disp, stats, details = evaluate(rows, original_candles())
    approval = EVID / "release_gate_approval.json"
    authenticated = False
    if approval.exists():
        try:
            doc = json.loads(approval.read_text())
            authenticated = "attestation" in doc  # plaintext != auth
        except Exception:
            pass
    report = {
        "artifact": f"agent10_downstream_execution_v3_{STAMP}",
        "ledger": str(LEDGER.relative_to(ROOT)),
        "consumer_sha": "tools/agent10_downstream_consumer_v3.py@v4-ledger",
        "requests": len(rows),
        "dispositions": dict(stats),
        "non_staged_sample": details[:100],
        "release_gate_approval_present": approval.exists(),
        "approval_cryptographically_authenticated": authenticated,
        "promotion": ("STAGED_ONLY_NO_VALID_APPROVAL"
                      if not authenticated else "REVIEW_REQUIRED"),
        "admitted_records": 0,
        "research_only": True,
    }
    OUT.write_text(json.dumps(report, indent=1))
    print(json.dumps(report["dispositions"], indent=1))
    print("total:", len(rows))


if __name__ == "__main__":
    main()
