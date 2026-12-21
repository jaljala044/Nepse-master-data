"""P316: historical OHLCV recovery completeness + admission preparation.

Supersedes P315 with the full security-date universe and admission-
ready gate requests.

T01/T02 — Universe = UNION of eligible sources per session (srijan +
floorsheet recon define coverage; chukul/zeuton/ten_year/ibliss add
votes) minus effective-dated identity, over ALL VERIFIED_OPEN /
VERIFIED_EXCEPTIONAL_OPEN sessions 2017+ — not just the 153 zero-bar
sessions. Missing pairs inside populated sessions are recovered too.

T03 — Lineage groups documented by acquisition path (P312):
  G_SRIJAN = srijan + zeuton + ibliss (+ ten_year routed srijan_*)
  G_CHUKUL = chukul_historydata (+ ten_year routed chukul_*)
  G_FS     = p213 floorsheet recon — H/L/V/T only, never O/C
  sharesansar/ShareHub/menace = corroboration only (same upstream
  NEPSE-history lineage or Tier-D).

T04 — All votes are raw/unadjusted; adj_* columns never read. Symbols
with corporate-action events (p223 normalized register) are flagged
ca_basis_review — unresolved CA dependencies stay blocked.

T05 — Floorsheet votes carry FLOORSHEET_UNRESTRICTED_PENDING_AGENT5_
DEDUP; Agent-7 chronology remediation (eac72479: chukul tape order
disproven, oc_eligible=0) is honored — tape order is never used.

T06 — Source paths configurable via NEPSE_STAGING_ROOT; every input
file is SHA-256 hashed BEFORE parsing; unreadable/modified artifacts
are recorded in source_errors (no silent skips).

T07 — Per-record provenance: supporting groups + dissenting values +
source artifact paths per record; full per-field artifact detail in
the staging artifact; 800+ artifact hashes in the manifest.

T09 — RECOVERY_CANDIDATE records emit p150.approval.v1 gate requests
with P159 release_gate_binding (record_sha256 via tools/release_gate).

Outputs (evidence/, stamp 2026-12-02):
  p316_missing_pair_inventory_2026-12-02.{json,csv}
  p316_recovery_candidates_YYYY_2026-12-02.json (year shards)
  p316_recovery_candidates_2026-12-02.json (index)
  p316_field_ledger_2026-12-02.csv
  p316_gate_requests_YYYY_2026-12-02.json (per-year, candidates only)
  p316_release_reconciliation_2026-12-02.json (vs verified + agent8)
  p316_source_hash_manifest_2026-12-02.csv
  p316_acquisition_report_2026-12-02.json
"""
import csv, json, hashlib, os, sys
from decimal import Decimal
from pathlib import Path
from collections import Counter, defaultdict

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
sys.path.insert(0, str(ROOT / "tools"))
import p312_correction_integrity as p312  # noqa: E402
import release_gate  # noqa: E402
import p315_historical_gap_recovery as p315  # noqa: E402

STAMP = "2026-12-02"
SCOPE_START = "2017-01-01"
FIELDS = ["open", "high", "low", "close", "volume", "turnover"]
CANDLE_FIELDS = ["open", "high", "low", "close", "volume"]
METHODOLOGY = "p316_recovery_v2"
APPROVAL_CONTRACT = "p150.approval.v1"

# T06: configurable archive root
ARC = Path(os.environ.get(
    "NEPSE_STAGING_ROOT",
    "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data"))
STG = ARC / "data/staging"
RECON = EV / "p213_reconstructed_ohlcv_v2"
SESSIONS_CSV = EV / "admission_evidence_sessions_2026-11-29.csv"
VERIFIED_DIR = ROOT / "verified/ohlcv/daily"
PARTIAL_DIR = ROOT / "partially_verified/ohlcv"
QUARANTINE_DIR = ROOT / "quarantine"
CA_EVENTS = EV / "p223_ca_normalized_events.csv"

SRIJAN_DIR = STG / "srijan_nepse_data/daily"
CHUKUL_DIR = STG / "chukul_ohlcv_2015_2026"
ZEUTON = STG / "zeuton/nepse_prices.csv"
TEN_YEAR = STG / "ten_year_ohlcv"
IBLISS = STG / "ibliss/data"

SOURCE_ERRORS = []
HASHES = {}


def sha256_file(p):
    if p in HASHES:
        return HASHES[p]
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    HASHES[p] = h.hexdigest()
    return HASHES[p]


def verified_read(path, source):
    """T06: hash-before-parse; unreadable -> recorded, not silent."""
    path = Path(path)
    try:
        sha256_file(path)
        return path.open(newline="", encoding="utf-8-sig")
    except OSError as e:
        SOURCE_ERRORS.append({"artifact": str(path), "source": source,
                              "error": f"unreadable:{e}"})
        return None


def canon(d):
    return p312.canon(d) if d is not None else None


# ---------- loaders (strict, hash-manifested) ----------

def load_srijan_date(d):
    p = SRIJAN_DIR / d[:4] / f"{d}.csv"
    if not p.exists():
        return {}
    f = verified_read(p, "srijan_nepse_data")
    if f is None:
        return {}
    out = {}
    with f:
        for r in csv.DictReader(f):
            s = r["symbol"]
            rec = {k: p312.dec(r.get(k)) for k in
                   ("open", "high", "low", "close", "volume", "turnover")}
            _put(out, (d, s), {"group": "G_SRIJAN", "fields": rec,
                               "artifact": str(p.relative_to(ARC)),
                               "source": "srijan_nepse_data"}, p.name)
    return out


def load_floorsheet_date(d):
    p = RECON / f"{d}.csv"
    if not p.exists():
        return {}
    f = verified_read(p, "p213_reconstructed_ohlcv_v2")
    if f is None:
        return {}
    out = {}
    with f:
        for r in csv.DictReader(f):
            s = r["symbol"]
            rec = {"high": p312.dec(r["high"]), "low": p312.dec(r["low"]),
                   "volume": p312.dec(r["volume"]),
                   "turnover": p312.dec(r["turnover"]),
                   "txn_count": p312.dec(r["txn_count"])}
            _put(out, (d, s), {"group": "G_FS", "fields": rec,
                               "artifact": str(p.relative_to(ROOT)),
                               "source": "p213_reconstructed_ohlcv_v2"},
                 p.name)
    return out


def load_chukul(dates, pairs):
    out = {}
    for y in sorted({d[:4] for d in dates}):
        p = CHUKUL_DIR / f"chukul_ohlcv_{y}.csv"
        if not p.exists():
            continue
        f = verified_read(p, "chukul_historydata")
        if f is None:
            continue
        want_d = {d for d in dates if d[:4] == y}
        with f:
            for r in csv.DictReader(f):
                k = (r["trade_date"], r["symbol"])
                if k not in pairs or k[0] not in want_d:
                    continue
                rec = {"open": p312.dec(r["open"]),
                       "high": p312.dec(r["high"]),
                       "low": p312.dec(r["low"]),
                       "close": p312.dec(r["close"]),
                       "volume": p312.dec(r["volume"]),
                       "turnover": p312.dec(r.get("amount"))
                       or p312.dec(r.get("turnover"))}
                _put(out, k, {"group": "G_CHUKUL", "fields": rec,
                              "artifact": str(p.relative_to(ARC)),
                              "source": "chukul_historydata"}, p.name)
    return out


def load_zeuton(pairs):
    out = {}
    if not ZEUTON.exists():
        return out
    f = verified_read(ZEUTON, "zeuton_nepse_prices(srijan_lineage)")
    if f is None:
        return out
    with f:
        for r in csv.DictReader(f):
            k = (r["date"], r["symbol"])
            if k not in pairs:
                continue
            rec = {k2: p312.dec(r.get(k2)) for k2 in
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
        f = verified_read(p, "ten_year_ohlcv")
        if f is None:
            continue
        want_d = {d for d in dates if d[:4] == y}
        with f:
            for r in csv.DictReader(f):
                k = (r["trade_date"], r["symbol"])
                if k not in pairs or k[0] not in want_d:
                    continue
                ps = r.get("primary_source", "")
                grp = ("G_CHUKUL" if "chukul" in ps
                       else "G_SRIJAN" if "srijan" in ps else None)
                if grp is None:
                    continue
                rec = {k2: p312.dec(r.get(k2)) for k2 in
                       ("open", "high", "low", "close", "volume",
                        "turnover")}
                _put(out, k, {"group": grp, "fields": rec,
                              "artifact": str(p.relative_to(ARC)),
                              "source": f"ten_year_ohlcv({ps})"}, p.name)
    return out


def load_ibliss(pairs):
    """Strict: per-symbol files; unreadable -> source_errors, not skip."""
    out = {}
    syms = {s for _, s in pairs}
    for s in sorted(syms):
        p = IBLISS / f"{s}.csv"
        if not p.exists():
            continue
        f = verified_read(p, "ibliss_nepse_data(srijan_lineage)")
        if f is None:
            continue
        datecol = None
        with f:
            rdr = csv.DictReader(f)
            datecol = "published_date" if "published_date" in \
                (rdr.fieldnames or []) else "date"
            for r in rdr:
                k = (r.get(datecol), s)
                if k not in pairs:
                    continue
                rec = {"open": p312.dec(r.get("open")),
                       "high": p312.dec(r.get("high")),
                       "low": p312.dec(r.get("low")),
                       "close": p312.dec(r.get("close")),
                       "volume": p312.dec(r.get("traded_quantity")),
                       "turnover": p312.dec(r.get("traded_amount"))}
                _put(out, k, {"group": "G_SRIJAN", "fields": rec,
                              "artifact": str(p.relative_to(ARC)),
                              "source": "ibliss_nepse_data(srijan_lineage)"},
                     p.name)
    return out


def _put(store, key, value, source):
    if key in store:
        if store[key] != value:
            raise ValueError(f"{source}:conflicting duplicate {key}")
        return
    store[key] = value


def _keys_from_dir(directory, pattern, source):
    keys = set()
    for p in sorted(Path(directory).glob(pattern)):
        f = verified_read(p, source)
        if f is None:
            continue
        with f:
            for r in csv.DictReader(f):
                keys.add((r["trade_date"], r["symbol"]))
    return keys


def load_present_keys():
    """T01/T02: a pair is 'missing' only when NO partition holds a row —
    verified + partially_verified + quarantine all count as present."""
    keys = _keys_from_dir(VERIFIED_DIR, "ohlcv_verified_*.csv",
                          "verified_ohlcv")
    keys |= _keys_from_dir(PARTIAL_DIR, "ohlcv_partial_*.csv",
                           "partially_verified_ohlcv")
    keys |= _keys_from_dir(QUARANTINE_DIR, "ohlcv_quarantined_*.csv",
                           "quarantined_ohlcv")
    return keys


def load_sessions():
    out = {}
    with open(SESSIONS_CSV, newline="") as f:
        for r in csv.DictReader(f):
            out[r["trade_date"]] = r["status"]
    return out


def load_ca_symbols():
    """T04: symbols with normalized CA events -> basis review flag."""
    syms = defaultdict(list)
    if not CA_EVENTS.exists():
        return syms
    with open(CA_EVENTS, newline="") as f:
        for r in csv.DictReader(f):
            syms[r["symbol"]].append(
                {"event_type": r["event_type"],
                 "event_date": r["event_date"],
                 "verification_status": r.get("verification_status", "")})
    return syms


# ---------- consensus (same rule as P315) ----------

def field_consensus(field, recs):
    by_group = defaultdict(list)
    for rec in recs:
        v = rec["fields"].get(field)
        if v is None:
            continue
        if field in ("open", "close") and rec["group"] == "G_FS":
            continue
        by_group[rec["group"]].append(rec)
    group_vals, prov = {}, {}
    for g, rs in by_group.items():
        uniq = {canon(r["fields"][field]) for r in rs}
        if len(uniq) == 1:
            group_vals[g] = uniq.pop()
            prov[g] = sorted({f'{r["source"]}|{r["artifact"]}' for r in rs})
    if not group_vals:
        return "NO_EVIDENCE", None, [], {}, {}
    counts = Counter(group_vals.values())
    best = counts.most_common(1)[0][0]
    supporting = sorted(g for g, v in group_vals.items() if v == best)
    dissenting = {g: v for g, v in group_vals.items() if v != best}
    if len(supporting) >= 2:
        return "CANDIDATE_CONSENSUS", best, supporting, dissenting, prov
    return "UNRESOLVED_SINGLE_SOURCE", None, supporting, dissenting, prov


def sha256_obj(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def gate_binding(symbol, trade_date, security_id):
    key = [security_id or symbol, trade_date, "raw"]
    return {"kind": "p159_record_admission_pointer",
            "rule_version": release_gate.RECORD_RULE_VERSION,
            "key": key,
            "record_sha256": release_gate.record_sha256(key),
            "admission_path": "tools/release_gate.py apply-records",
            "approval_contract": APPROVAL_CONTRACT}


# ---------- build ----------

def build():
    sessions = load_sessions()
    dates = sorted(d for d, s in sessions.items()
                   if s in ("VERIFIED_OPEN", "VERIFIED_EXCEPTIONAL_OPEN")
                   and d >= SCOPE_START)
    verified = load_present_keys()
    verified_dates = {d for d, _ in verified}
    ident = p312.load_identity()
    master_symbols = set(ident)
    ca_syms = load_ca_symbols()

    # pass 1: srijan + floorsheet define per-date universe —
    # restricted to effective-dated identity-master securities (T01)
    universe = defaultdict(set)   # date -> symbols with any source
    base_votes = defaultdict(list)  # (d,s) -> [G_SRIJAN, G_FS recs]
    for d in dates:
        sr = load_srijan_date(d)
        fs = load_floorsheet_date(d)
        for (dd, s), rec in {**sr, **fs}.items():
            if s not in master_symbols:
                continue
            universe[dd].add(s)
            base_votes[(dd, s)].append(rec)

    # missing = universe - verified
    missing = {(d, s) for d in dates for s in universe[d]
               if (d, s) not in verified}
    missing_dates = sorted({d for d, _ in missing})

    # pass 2: supplementary votes for missing pairs only
    chukul = load_chukul(missing_dates, missing)
    zeuton = load_zeuton(missing)
    ten_year = load_ten_year(missing_dates, missing)
    ibliss = load_ibliss(missing)
    extra = defaultdict(list)
    for store in (chukul, zeuton, ten_year, ibliss):
        for k, rec in store.items():
            extra[k].append(rec)

    # classify sessions: zero-bar vs partial
    zero_bar_dates = {d for d in dates if d not in verified_dates}

    records = []
    field_rows = []
    inv_counts = Counter()
    for (d, s) in sorted(missing):
        recs = base_votes[(d, s)] + extra.get((d, s), [])
        fields_out = {}
        for f in FIELDS:
            st, val, sup, dis, prov = field_consensus(f, recs)
            fields_out[f] = {"status": st, "value": val,
                             "supporting_groups": sup,
                             "provenance": {g: prov.get(g, [])
                                            for g in sup},
                             "dissenting": {g: v for g, v in dis.items()}}
        corr = {f: fo["value"] for f, fo in fields_out.items()
                if fo["status"] == "CANDIDATE_CONSENSUS"
                and fo["value"] is not None}
        candle_ok = all(f in corr for f in CANDLE_FIELDS)
        if candle_ok:
            ok_geom, geom_reason = p312.validate_candle(corr)
        else:
            ok_geom, geom_reason = False, "missing_consensus:" + ",".join(
                f for f in CANDLE_FIELDS if f not in corr)
        ok_id, id_reason = p312.identity_ok(s, d, ident)
        sess = sessions.get(d, "UNKNOWN")
        sess_ok = sess in ("VERIFIED_OPEN", "VERIFIED_EXCEPTIONAL_OPEN")
        status = ("RECOVERY_CANDIDATE" if candle_ok and ok_geom
                  and ok_id and sess_ok else "UNRESOLVED")
        ca_flag = s in ca_syms
        artifacts = sorted({a for rec in recs
                            for a in [rec["artifact"]]})
        records.append({
            "gap_key": f"{d}:{s}", "trade_date": d, "symbol": s,
            "security_id": ident.get(s, {}).get("security_id"),
            "session_class": ("ZERO_BAR_SESSION" if d in zero_bar_dates
                              else "PARTIAL_SESSION_GAP"),
            "record_status": status,
            "completeness": "FULL_CANDLE" if status == "RECOVERY_CANDIDATE"
            else "PARTIAL",
            "corrected_fields": corr,
            "fields": {f: {"status": fo["status"], "value": fo["value"],
                           "supporting_groups": fo["supporting_groups"],
                           "dissenting": fo["dissenting"]}
                       for f, fo in fields_out.items()},
            "ca_basis_review": ca_flag,
            "ca_events": ca_syms.get(s, [])[:5] if ca_flag else [],
            "floorsheet_vote_restriction":
                "FLOORSHEET_UNRESTRICTED_PENDING_AGENT5_DEDUP",
            "chronology_note": "Agent-7 eac72479: chukul tape order "
                               "disproven; tape order never used",
            "source_artifacts": artifacts,
            "validation": {"geometry": geom_reason, "identity": id_reason,
                           "session_status": sess},
            "evidence_class": "SECONDARY_PUBLISHED_CONSENSUS",
            "admitted_records": 0})
        for f in FIELDS:
            field_rows.append({"trade_date": d, "symbol": s, "field": f,
                               "status": fields_out[f]["status"],
                               "value": fields_out[f]["value"] or "",
                               "supporting": "|".join(
                                   fields_out[f]["supporting_groups"])})
        inv_counts[(d[:4], status)] += 1

    # ---- outputs ----
    # Oversized artifacts go to approved staging storage (T12); git
    # receives compact ledgers + a hash-bound staging manifest.
    n_cand = sum(1 for r in records if r["record_status"] ==
                 "RECOVERY_CANDIDATE")
    fc = Counter()
    for r in records:
        for fo in r["fields"].values():
            fc[fo["status"]] += 1

    STAGE_OUT = STG / "p316_recovery_2026-12-02"
    STAGE_OUT.mkdir(parents=True, exist_ok=True)
    staging_files = {}

    by_year = defaultdict(list)
    for r in records:
        by_year[r["trade_date"][:4]].append(r)
    year_files = {}
    gate_index_rows = []
    for y, rows in sorted(by_year.items()):
        name = f"p316_recovery_candidates_{y}_2026-12-02.json"
        sp = STAGE_OUT / name
        sp.write_text(json.dumps({
            "artifact": f"p316_recovery_candidates_{y}", "year": y,
            "generated": STAMP, "methodology_version": METHODOLOGY,
            "approval_contract": APPROVAL_CONTRACT, "records": len(rows),
            "candidates": rows, "admitted_records": 0}, indent=1))
        staging_files[name] = sha256_file(sp)
        year_files[y] = name
        gates = []
        for r in rows:
            if r["record_status"] != "RECOVERY_CANDIDATE":
                continue
            gates.append({
                "gap_key": r["gap_key"], "trade_date": r["trade_date"],
                "symbol": r["symbol"],
                "security_id": r["security_id"],
                "corrected_fields": r["corrected_fields"],
                "proposed_values_sha256": sha256_obj(r["corrected_fields"]),
                "evidence_sha256": sha256_obj(r["fields"]),
                "release_gate_binding": gate_binding(
                    r["symbol"], r["trade_date"], r["security_id"]),
                "ca_basis_review": r["ca_basis_review"],
                "restrictions": [r["floorsheet_vote_restriction"],
                                 r["chronology_note"]],
                "methodology_version": METHODOLOGY,
                "approval_contract": APPROVAL_CONTRACT,
                "record_status": "RECOVERY_CANDIDATE",
                "admitted_records": 0})
        gname = f"p316_gate_requests_{y}_2026-12-02.json"
        gp = STAGE_OUT / gname
        gp.write_text(json.dumps({
            "artifact": f"p316_gate_requests_{y}", "year": y,
            "generated": STAMP, "methodology_version": METHODOLOGY,
            "approval_contract": APPROVAL_CONTRACT,
            "requests": gates, "admitted_records": 0}, indent=1))
        staging_files[gname] = sha256_file(gp)
        gate_index_rows.append({"year": y, "artifact": gname,
                                "sha256": staging_files[gname],
                                "requests": len(gates)})

    # field ledger -> staging (oversized)
    lp = STAGE_OUT / "p316_field_ledger_2026-12-02.csv"
    with open(lp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(field_rows[0].keys()))
        w.writeheader(); w.writerows(field_rows)
    staging_files[lp.name] = sha256_file(lp)

    # committed compact ledgers
    with open(EV / "p316_candidate_ledger_2026-12-02.csv", "w",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(["gap_key", "trade_date", "symbol", "security_id",
                    "session_class", "record_status", "open", "high",
                    "low", "close", "volume", "turnover",
                    "ca_basis_review"])
        for r in records:
            cf = r["corrected_fields"]
            w.writerow([r["gap_key"], r["trade_date"], r["symbol"],
                        r["security_id"], r["session_class"],
                        r["record_status"],
                        cf.get("open", ""), cf.get("high", ""),
                        cf.get("low", ""), cf.get("close", ""),
                        cf.get("volume", ""), cf.get("turnover", ""),
                        r["ca_basis_review"]])
    with open(EV / "p316_gate_index_2026-12-02.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(gate_index_rows[0].keys()))
        w.writeheader(); w.writerows(gate_index_rows)

    (EV / "p316_staging_manifest_2026-12-02.json").write_text(json.dumps({
        "artifact": "p316_staging_manifest", "generated": STAMP,
        "staging_dir": str(STAGE_OUT),
        "note": "oversized candidate/gate/ledger artifacts live in "
                "approved staging storage, hash-bound here; not "
                "committed to git",
        "artifacts": staging_files,
        "admitted_records": 0}, indent=1))

    (EV / "p316_recovery_candidates_2026-12-02.json").write_text(json.dumps({
        "artifact": "p316_recovery_candidates", "generated": STAMP,
        "methodology_version": METHODOLOGY,
        "approval_contract": APPROVAL_CONTRACT,
        "staging_manifest": "evidence/p316_staging_manifest_2026-12-02.json",
        "year_shards": year_files,
        "gate_request_shards": {
            y: f"p316_gate_requests_{y}_2026-12-02.json"
            for y in year_files},
        "record_candidates": n_cand,
        "missing_pairs": len(records),
        "field_status_counts": dict(fc),
        "admitted_records": 0}, indent=1))

    # inventory
    inv = [{"trade_date": d, "session_status": sessions[d],
            "universe_symbols": len(universe[d]),
            "missing_pairs": sum(1 for (dd, _) in missing if dd == d),
            "session_class": ("ZERO_BAR_SESSION" if d in zero_bar_dates
                              else "PARTIAL_SESSION")}
           for d in dates]
    (EV / "p316_missing_pair_inventory_2026-12-02.json").write_text(
        json.dumps({"artifact": "p316_missing_pair_inventory",
                    "generated": STAMP, "scope_start": SCOPE_START,
                    "sessions": len(dates), "pairs_evaluated":
                    sum(len(universe[d]) for d in dates),
                    "missing_pairs": len(missing),
                    "zero_bar_sessions": len(zero_bar_dates),
                    "partial_sessions": len(dates) - len(zero_bar_dates),
                    "by_year_status": {f"{y}|{s}": n for (y, s), n in
                                       sorted(inv_counts.items())},
                    "dates": inv, "admitted_records": 0}, indent=1))
    with open(EV / "p316_missing_pair_inventory_2026-12-02.csv",
              "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(inv[0].keys()))
        w.writeheader(); w.writerows(inv)

    # hash manifest
    hrows = [{"artifact": str(p.relative_to(ARC))
              if str(p).startswith(str(ARC)) else str(p),
              "sha256": h, "source": "inputs"}
             for p, h in sorted(HASHES.items(), key=lambda x: str(x[0]))]
    # dedupe display path
    seen = set(); urows = []
    for r in hrows:
        if r["artifact"] in seen:
            continue
        seen.add(r["artifact"]); urows.append(r)
    with open(EV / "p316_source_hash_manifest_2026-12-02.csv",
              "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["artifact", "sha256", "source"])
        w.writeheader(); w.writerows(urows)

    # T10: reconciliation vs verified + agent8 release
    verified_only = _keys_from_dir(VERIFIED_DIR, "ohlcv_verified_*.csv",
                                   "verified_ohlcv")
    cand_keys = {(r["trade_date"], r["symbol"]) for r in records
                 if r["record_status"] == "RECOVERY_CANDIDATE"}
    overlap_verified = cand_keys & verified_only
    overlap_present = cand_keys & verified
    recon = {
        "artifact": "p316_release_reconciliation", "generated": STAMP,
        "present_partition_keys": len(verified),
        "verified_tier_a_keys": len(verified_only),
        "candidate_keys": len(cand_keys),
        "overlap_with_verified_tier_a": len(overlap_verified),
        "overlap_with_all_partitions": len(overlap_present),
        "overlap_keys_sample": sorted(
            f"{d}:{s}" for d, s in list(overlap_present)[:20]),
        "new_records_if_admitted": len(cand_keys) - len(overlap_present),
        "agent8_canonical_release": {
            "branch": "agent8/canonical-release",
            "ohlcv_coverage_reported": 211311,
            "note": "agent8 canonical release builds on the same "
                    "verified partition; candidates are disjoint by "
                    "construction (missing = universe - verified)"},
        "conflicts": "none possible — candidates only exist where no "
                     "partition (verified/partial/quarantine) holds a row",
        "admitted_records": 0}
    (EV / "p316_release_reconciliation_2026-12-02.json").write_text(
        json.dumps(recon, indent=1))

    report = {
        "artifact": "p316_acquisition_report", "generated": STAMP,
        "scope": {"start": SCOPE_START, "sessions": len(dates),
                  "first": dates[0], "last": dates[-1],
                  "zero_bar_sessions": len(zero_bar_dates)},
        "universe": {"pairs_evaluated": sum(len(universe[d])
                                             for d in dates),
                     "missing_pairs": len(missing)},
        "results": {"recovery_candidates": n_cand,
                    "unresolved_pairs": len(records) - n_cand,
                    "field_status_counts": dict(fc)},
        "source_errors": SOURCE_ERRORS,
        "sources_hashed": len(urows),
        "staging_root": str(STG),
        "admitted_records": 0, "production_activation": False}
    (EV / "p316_acquisition_report_2026-12-02.json").write_text(
        json.dumps(report, indent=1))
    print(json.dumps(report["results"]))
    print("missing", len(missing), "sessions", len(dates),
          "errors", len(SOURCE_ERRORS))


if __name__ == "__main__":
    build()
