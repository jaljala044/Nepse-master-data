#!/usr/bin/env python3
"""G12 — effective-dated security master (2015+ evidence window).

Sources (all hash-bound, read-only):
  - NEPSE security_classification_all capture (P349): authoritative
    listingDate / isin / instrumentType for EQ securities.
  - NEPSE security_list_all_statuses capture (P349): 942 securities with
    snapshot activeStatus A/D/S/I.
  - Official today_price payloads (staging raw): per-date
    symbol<->securityId<->securityName observations.
  - ShareSansar staged histories: first/last observed trade dates.
  - g06 SID resolution: non-equity instrument classes.

Rules: no fabricated delisting/symbol-change dates; snapshot status is
never back-projected; ticker reuse flagged, never silently merged.
"""
import csv
import glob
import hashlib
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CAP = ROOT / "evidence/captures/p349_2026-12-03"
import os
STG = Path(os.environ.get(
    "NEPSE_STAGING_ROOT",
    "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/data/"
    "staging/continuous_ingest"))
SS_LIVE = Path(os.environ.get(
    "NEPSE_SS_DIR",
    "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/data/"
    "staging/sharesansar_history_live"))
OUT_CSV = ROOT / "evidence/g12_effective_dated_security_master_2026-12-04.csv"
OUT_JSON = ROOT / "evidence/g12_effective_dated_security_master_2026-12-04.json"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def instrument_class(name, eq_flag, lc_type=""):
    """listed_companies instrumentType is authoritative where present;
    EQ classification feed confirms current equities; name keywords are
    the last resort and yield OTHER_NON_EQUITY only as a weak default.
    Absence from the current EQ feed does NOT imply non-equity —
    delisted equities drop off that feed (SFCL/Agent-7 conflict)."""
    lc = (lc_type or "").strip().lower()
    if lc == "equity":
        return "EQUITY"
    if lc == "non-convertible debentures":
        return "DEBENTURE"
    if lc == "mutual funds":
        return "MUTUAL_FUND"
    if lc == "preference shares":
        return "PREFERENCE_SHARE"
    if eq_flag:
        return "EQUITY"
    n = (name or "").lower()
    if "mutual fund" in n or n.endswith(" fund"):
        return "MUTUAL_FUND"
    if "debenture" in n or "bond" in n:
        return "DEBENTURE"
    if "preference" in n:
        return "PREFERENCE_SHARE"
    if "right" in n:
        return "RIGHT"
    # official securityName "Promoter Share" variants (Promoter /
    # Promotor / Promoer / Prmoter) — authoritative payload text, not a
    # symbol pattern. Promoter shares are a distinct NEPSE instrument
    # type, absent from the EQ feed and listed_companies register.
    if any(v in n for v in ("promoter", "promotor", "promoer", "prmoter")):
        return "PROMOTER_SHARE"
    # no positive non-equity evidence — unknown, not NON_EQUITY
    return "UNCLASSIFIED"


def _last_first_from_payload(p):
    try:
        d = json.loads(Path(p).read_text())
        rows = d if isinstance(d, list) else \
            d.get("data") or d.get("history") or d.get("rows") or []
        dates = []
        for r in rows:
            if isinstance(r, dict):
                for k in ("date", "trading_date", "trade_date", "Date"):
                    if r.get(k):
                        dates.append(str(r[k])[:10])
                        break
            elif isinstance(r, (list, tuple)) and r:
                dates.append(str(r[0])[:10])
        ds = sorted(dates)
        return (ds[0], ds[-1]) if ds else (None, None)
    except Exception:
        return None, None


def ss_first_last(sym):
    """First/last row date in staged ShareSansar history (evidence of
    observed trading presence, not lifecycle proof). Checks the ingest
    RAW revisions first (authoritative for this pipeline), then the
    legacy SS_LIVE mirror."""
    import re
    raw_dir = STG / "raw/sharesansar_history"
    best, best_rev = None, -1
    if raw_dir.is_dir():
        for p in raw_dir.glob(f"{sym}*.json"):
            m = re.fullmatch(re.escape(sym) + r"(?:\.r(\d+))?\.json",
                             p.name)
            if not m:
                continue
            rev = int(m.group(1) or 0)
            if rev >= best_rev:
                best, best_rev = p, rev
    if best is not None:
        ff, fl = _last_first_from_payload(best)
        if ff:
            return ff, fl
    p = SS_LIVE / f"{sym}.json"
    if not p.exists():
        return None, None
    return _last_first_from_payload(p)


def main():
    cls = json.loads((CAP / "security_classification_all.json").read_text())
    allst = json.loads(
        (CAP / "security_list_all_statuses.json").read_text())
    eq = {c["symbol"]: c for c in cls}
    status_by_id = {str(s["id"]): s for s in allst}
    status_by_sym = {s["symbol"]: s for s in allst}

    # official payload observations: symbol -> set(security_id),
    # security_id -> symbol, per-date presence
    sym_sids = defaultdict(set)
    sid_sym = {}
    payload_files = sorted(glob.glob(
        str(STG / "raw/nepse_official_today_price/*.json")))
    payload_digests = {Path(f).name: sha(f) for f in payload_files}
    for f in payload_files:
        try:
            d = json.loads(Path(f).read_text())
        except Exception:
            continue
        for c in (d.get("content") or []):
            s, sid = c.get("symbol"), c.get("securityId")
            if s and sid is not None:
                sym_sids[s].add(str(sid))
                sid_sym.setdefault(str(sid), s)

    # g06 non-equity resolution: maps security_id -> {symbol, class}.
    # Keys are IDs, NOT symbols — resolve symbol->sid via the values.
    g06_path = ROOT / "evidence/g06_sid_pseudo_key_resolution_2026-12-04.json"
    g06 = json.loads(g06_path.read_text()) if g06_path.exists() else {}
    g06_sid_to_sym = {k: v["symbol"]
                      for k, v in g06.get("resolved", {}).items()}
    g06_sym_to_sid = {v["symbol"]: k
                      for k, v in g06.get("resolved", {}).items()}

    # Agent-7/NEPSEpy listed_companies register — authoritative
    # instrumentType incl. DELISTED equities absent from the EQ feed
    lc_path = Path(os.environ.get(
        "NEPSE_LC_CSV",
        "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/data/"
        "staging/nepsepy_2026-11-23/listed_companies.csv"))
    lc = {}
    if lc_path.exists():
        with open(lc_path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                sym = (r.get("symbol") or "").strip()
                if sym:
                    lc[sym] = {
                        "id": (r.get("id") or "").strip(),
                        "instrument_type": (r.get("instrumentType")
                                            or "").strip(),
                        "status": (r.get("status") or "").strip()}

    ss_files = sorted(SS_LIVE.glob("*.json")) \
        if SS_LIVE.is_dir() else []
    ss_count = len(ss_files)
    ss_h = hashlib.sha256()
    for sf in ss_files:
        ss_h.update(sf.name.encode())
        ss_h.update(sha(sf).encode())
    ss_combined = ss_h.hexdigest()
    ss_raw_dir = STG / "raw/sharesansar_history"
    ss_raw_files = sorted(ss_raw_dir.glob("*.json")) \
        if ss_raw_dir.is_dir() else []
    ss_raw_h = hashlib.sha256()
    for sf in ss_raw_files:
        ss_raw_h.update(sf.name.encode())
        ss_raw_h.update(sha(sf).encode())

    symbols = sorted(set(eq) | set(status_by_sym) | set(sym_sids)
                     | set(g06_sid_to_sym.values()) | set(lc))
    rows = []
    for sym in symbols:
        e = eq.get(sym)
        st = status_by_sym.get(sym)
        sid = None
        if e:
            sid = str(e.get("id"))
        elif st:
            sid = str(st.get("id"))
        else:
            # resolve via payload/g06 symbol->sid maps
            cands = sym_sids.get(sym, set())
            if len(cands) == 1:
                sid = sorted(cands)[0]
            elif sym in g06_sym_to_sid:
                sid = g06_sym_to_sid[sym]
        name = (e or {}).get("issuerName") or (st or {}).get(
            "securityName") or ""
        lc_row = lc.get(sym, {})
        icls = instrument_class(name, bool(e),
                                lc_row.get("instrument_type", ""))
        if not e and not st and sym in lc:
            # identity only in listed_companies — adopt its id
            sid = sid or lc_row.get("id", "")
        if g06.get("resolved") and sid in g06["resolved"]:
            icls = g06["resolved"][sid]["instrument_class"]
        listing = (e or {}).get("listingDate") or ""
        active = (st or {}).get("activeStatus") or \
            lc_row.get("status", "")
        ff, fl = ss_first_last(sym) if icls == "EQUITY" else (None, None)
        eff_from = listing or ff or ""
        eff_to = ""  # never fabricate delist dates
        ev = []
        if e:
            ev.append("p349_security_classification_all")
        if st:
            ev.append("p349_security_list_all_statuses")
        if sym in lc:
            ev.append("nepsepy_listed_companies")
        if sym in sym_sids:
            ev.append("official_payload_observed")
        if ff:
            ev.append("sharesansar_staged_first_last")
        # lifecycle status semantics — snapshot D/S/I takes precedence
        # over instrument class (e.g. suspended microfinance WNLB)
        if active == "D":
            lifecycle_cls = "DELISTED_SNAPSHOT"
        elif active == "S":
            lifecycle_cls = "SUSPENDED_SNAPSHOT"
        elif active == "I":
            lifecycle_cls = "INACTIVE_SNAPSHOT"
        elif icls == "UNCLASSIFIED":
            lifecycle_cls = "CLASS_UNRESOLVED"
        elif icls == "PROMOTER_SHARE":
            lifecycle_cls = "PROMOTER_SHARE_INSTRUMENT"
        elif icls != "EQUITY":
            lifecycle_cls = "NON_EQUITY_INSTRUMENT"
        elif listing:
            lifecycle_cls = "LISTED_ACTIVE_EVIDENCED" if active == "A" \
                else "LISTED_STATUS_UNKNOWN"
        else:
            lifecycle_cls = "IDENTITY_OBSERVED_ONLY"
        rows.append({
            "security_id": sid or "", "symbol": sym,
            "instrument_class": icls,
            "isin": (e or {}).get("isin", ""),
            "listing_date": listing,
            "effective_from": eff_from, "effective_to": eff_to,
            "snapshot_active_status": active,
            "first_observed_trade": ff or "",
            "last_observed_trade": fl or "",
            "lifecycle_class": lifecycle_cls,
            "ticker_sid_conflicts": "|".join(sorted(sym_sids.get(sym, [])))
            if len(sym_sids.get(sym, ())) > 1 else "",
            "evidence": ";".join(ev)})

    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    from collections import Counter
    summ = {
        "artifact": "g12_effective_dated_security_master",
        "generated": "2026-12-04", "admitted_records": 0,
        "rows": len(rows),
        "class_counts": dict(Counter(r["instrument_class"] for r in rows)),
        "lifecycle_counts": dict(Counter(r["lifecycle_class"]
                                         for r in rows)),
        "with_listing_date": sum(1 for r in rows if r["listing_date"]),
        "with_observed_window": sum(
            1 for r in rows if r["first_observed_trade"]),
        "ticker_conflicts": [r["symbol"] for r in rows
                             if r["ticker_sid_conflicts"]],
        "sources": {
            "p349_classification": sha(CAP / "security_classification_all.json"),
            "p349_all_statuses": sha(CAP / "security_list_all_statuses.json"),
            "g06_resolution": sha(g06_path) if g06_path.exists() else None,
            "listed_companies": sha(lc_path) if lc_path.exists() else None},
        "input_manifest": {
            "official_payload_files": len(payload_files),
            "official_payloads_sha256": payload_digests,
            "ss_history_files": ss_count,
            "ss_history_combined_sha256": ss_combined,
            "ss_raw_revision_files": len(ss_raw_files),
            "ss_raw_combined_sha256": ss_raw_h.hexdigest(),
            "staging_root_env": "NEPSE_STAGING_ROOT",
            "ss_dir_env": "NEPSE_SS_DIR"},
        "semantics": "listing_date=official; effective_from=listing or "
                     "first observed trade; effective_to empty = open "
                     "(no fabricated delist); snapshot status never "
                     "back-projected; non-equity excluded from equity "
                     "certification scope",
        "financial": {"budget_usd": 0},
        "status": "READY_FOR_INDEPENDENT_REVIEW"}
    OUT_JSON.write_text(json.dumps(summ, indent=1) + "\n")
    print(json.dumps({k: summ[k] for k in
                      ("rows", "class_counts", "lifecycle_counts",
                       "with_listing_date", "with_observed_window")}))


if __name__ == "__main__":
    sys.exit(main())
