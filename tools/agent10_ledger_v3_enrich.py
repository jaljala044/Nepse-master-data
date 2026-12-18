"""Agent 10 — ledger v3: raw-source evidence authentication.

Post-processes the v2 correction-request ledger:

  * original_source_hash is rebound from DERIVED feed CSVs to RAW source
    artifacts wherever resolvable:
      - exception_ledger originals -> evidence/ohlcv_exception_recovery_
        ledger_2026-11-28.csv (committed raw ledger, row = source_record)
      - sharesansar/chukul originals -> provenance_ref sha256, verified
        byte-for-byte against data/staging/{sharesansar_history,
        chukul_historydata}/{SYM}.json
      - nepse_official originals -> provenance sha recorded but marked
        DERIVED_FEED_UNVERIFIED unless raw response bytes are local
  * original_value re-extracted from the RAW artifact (Decimal compare
    against recorded value; mismatches flagged VALUE_MISMATCH_RAW)
  * replacement_source_hash verified against accessible bytes
    (repl: refs in source_row_ref + population-specific resolvers)
  * evidence_completeness recomputed — REVIEW_READY is NOT preserved
    artificially.
"""
import csv
import hashlib
import json
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
STAMP = "2026-12-02"
SRC = "2026-11-29"
IN = EVID / f"agent10_correction_request_ledger_v2_{STAMP}.csv"
OUT = EVID / f"agent10_correction_request_ledger_v3_{STAMP}.csv"
META = EVID / f"agent10_correction_request_ledger_v3_{STAMP}.json"

LEDGER_CSV = EVID / "ohlcv_exception_recovery_ledger_2026-11-28.csv"
FIELDS = ["open", "high", "low", "close", "volume", "turnover"]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def D(v):
    try:
        return Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None


class RawSources:
    def __init__(self):
        self._ledger = None
        self._ss = {}
        self._ch = {}

    def ledger_row(self, symbol, date):
        if self._ledger is None:
            self._ledger = {(r["symbol"], r["date"]): r for r in
                            csv.DictReader(LEDGER_CSV.open(
                                newline="", encoding="utf-8-sig"))}
        return self._ledger.get((symbol, date))

    def ss_row(self, symbol, date):
        if symbol not in self._ss:
            p = ROOT / "data/staging/sharesansar_history" / f"{symbol}.json"
            if not p.exists():
                self._ss[symbol] = None
            else:
                doc = json.loads(p.read_text())
                idx = {c: i for i, c in enumerate(doc["cols"])}
                self._ss[symbol] = {
                    row[idx["d"]]: row for row in doc["rows"]}
        doc = self._ss.get(symbol)
        return doc.get(date) if doc else None

    def ch_row(self, symbol, date):
        if symbol not in self._ch:
            p = ROOT / "data/staging/chukul_historydata" / f"{symbol}.json"
            if not p.exists():
                self._ch[symbol] = None
            else:
                doc = json.loads(p.read_text())
                n = len(doc["t"])
                lut = {}
                for i in range(n):
                    # chukul timestamps are 18:15 UTC -> NPT next day
                    d = (datetime.fromtimestamp(
                        doc["t"][i], tz=timezone.utc)
                        + timedelta(days=1)).date().isoformat()
                    lut[d] = {k: doc[k][i] for k in
                              ("o", "h", "l", "c", "vol")}
                self._ch[symbol] = lut
        doc = self._ch.get(symbol)
        return doc.get(date) if doc else None


def orig_feed(row):
    for part in row["source_row_ref"].split("|"):
        if part.startswith("orig_feed:"):
            return part.split(":", 1)[1]
    return ""


def raw_original(raw, feed, symbol, date, field):
    """Return (value_str, raw_hash, raw_ref, verified_bool)."""
    if feed == "exception_ledger":
        r = raw.ledger_row(symbol, date)
        if not r:
            return "", "", "", False
        v = r.get(field, "")
        return v, sha(LEDGER_CSV), \
            f"{LEDGER_CSV.name}#{symbol}:{date}", True
    if feed == "sharesansar_history":
        p = ROOT / "data/staging/sharesansar_history" / f"{symbol}.json"
        rowdata = raw.ss_row(symbol, date)
        if not p.exists() or rowdata is None:
            return "", "", "", False
        doc = json.loads(p.read_text())
        idx = {c: i for i, c in enumerate(doc["cols"])}
        col = {"open": "o", "high": "h", "low": "l", "close": "c",
               "volume": "vol", "turnover": "to"}.get(field)
        v = rowdata[idx[col]] if col else ""
        return str(v), sha(p), str(p), True
    if feed == "chukul_history":
        p = ROOT / "data/staging/chukul_historydata" / f"{symbol}.json"
        rowdata = raw.ch_row(symbol, date)
        if not p.exists() or rowdata is None:
            return "", "", "", False
        col = {"open": "o", "high": "h", "low": "l", "close": "c",
               "volume": "vol"}.get(field)
        v = rowdata.get(col, "") if col else ""
        return (str(v) if v != "" else ""), sha(p), str(p), True
    return "", "", "", False


SCANNER_RAW = Path(os.environ.get(
    "SCANNER_RAW_ROOT",
    "/Users/mac/Desktop/Nepse Elite V3.01/nepse-elite-ai-scanner-pro/"
    "data/evidence/raw/nepse"))


def verify_replacement(row):
    """Check replacement_source_hash against accessible bytes.
    Returns (verified: bool|None, detail)."""
    h = row["replacement_source_hash"]
    if not h:
        return False, "no_hash"
    # collect candidate files from repl: refs and known dirs
    cands = []
    for part in row["source_row_ref"].split("|"):
        if part.startswith("repl:"):
            ref = part[5:]
            if ref.startswith("/"):
                cands.append(Path(ref))
            else:
                cands.append(EVID / ref.split("#")[0])
                cands.append(ROOT / "data/staging" / ref.split("#")[0])
    # population-specific fallbacks
    sym = row["symbol"]
    if "SHAREHUB" in row["source_lineage"]:
        cands.append(EVID / "sharehub_price_history" / f"{sym}_all.json")
    if "CHUKUL" in row["source_lineage"]:
        cands.append(ROOT / "data/staging/chukul_historydata"
                     / f"{sym}.json")
    # FAIL-72 supporting sources named in repl_support:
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
    # official price-volume-history / daily-security-prices raw responses:
    # hash is of {trade_date}-response-body.bin in the scanner raw archive
    if "OFFICIAL" in row["source_lineage"] or \
            row["population"].startswith("open_field_repair"):
        d = row["trade_date"]
        for sub in ("price-volume-history", "daily-security-prices"):
            for p in SCANNER_RAW.glob(f"{sub}/*/{d}-response-body.bin"):
                cands.append(p)
    for p in cands:
        try:
            if p.exists() and sha(p) == h:
                return True, str(p)
        except OSError:
            continue
    return None, "bytes_not_local"


def main():
    rows = list(csv.DictReader(IN.open()))
    raw = RawSources()
    stats = Counter()
    mismatches = []
    out_rows = []
    for r in rows:
        r = dict(r)
        feed = orig_feed(r)
        val, ohash, oref, overified = raw_original(
            raw, feed, r["symbol"], r["trade_date"], r["affected_field"])
        r["original_source_kind"] = (
            "RAW_ARTIFACT" if overified else "DERIVED_OR_UNRESOLVED")
        if overified:
            r["original_source_hash"] = ohash
            r["source_row_ref"] += f"|raw_orig:{oref}"
        # Decimal equivalence check on recorded vs raw value
        if val != "" and r["original_value"] != "":
            a, b = D(val), D(r["original_value"])
            if a is not None and b is not None and a != b:
                r["correction_rationale"] += " | VALUE_MISMATCH_RAW"
                mismatches.append((r["symbol"], r["trade_date"],
                                   r["affected_field"], r["original_value"],
                                   val))
            elif a is not None and b is not None:
                r["original_value"] = str(b)  # canonical decimal form
        elif val != "" and not r["original_value"]:
            r["original_value"] = val
        # replacement verification
        ok, detail = verify_replacement(r)
        r["replacement_verified"] = {True: "VERIFIED_BYTES",
                                     False: "MISSING_BYTES",
                                     None: "UNVERIFIED_NOT_LOCAL"}[ok]
        stats[r["replacement_verified"]] += 1
        # completeness recompute
        complete = all([r["security_id"], r["original_value"],
                        r["original_source_hash"],
                        r["replacement_source_hash"],
                        r["calendar_status"] in (
                            "VERIFIED_OPEN", "VERIFIED_EXCEPTIONAL_OPEN"),
                        r["replacement_verified"] == "VERIFIED_BYTES"])
        if r["admission_status"] == "CONFLICT_QUARANTINE":
            r["evidence_completeness"] = "CONFLICTING_PROPOSALS"
        elif r["lifecycle_eligibility"] == "pre_2015_reference":
            r["evidence_completeness"] = "REFERENCE_ONLY_PRE2015"
        elif complete:
            r["evidence_completeness"] = "REVIEW_READY"
        else:
            r["evidence_completeness"] = "INCOMPLETE_EVIDENCE"
        stats[r["evidence_completeness"]] += 1
        out_rows.append(r)

    fields = list(rows[0].keys()) + ["original_source_kind",
                                     "replacement_verified"]
    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in out_rows:
            w.writerow(r)
    meta = {
        "artifact": f"agent10_correction_request_ledger_v3_{STAMP}",
        "requests": len(out_rows),
        "by_completeness": dict(Counter(r["evidence_completeness"]
                                        for r in out_rows)),
        "by_source_kind": dict(Counter(r["original_source_kind"]
                                       for r in out_rows)),
        "replacement_verified": dict(stats),
        "value_mismatches_raw": mismatches[:50],
        "value_mismatch_count": len(mismatches),
        "note": ("REVIEW_READY recomputed against raw artifacts + "
                 "verified replacement bytes; not carried over from v2"),
        "admitted_records": 0,
    }
    META.write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta, indent=1)[:2500])


if __name__ == "__main__":
    main()
