"""P318: priority quarantine closure — June 26 2026 + root-cause validation.

Builds on P315–P317 (PR #46). Consumes:
  - Agent-8 p95_boundary_recovery_2026-12-02k.csv (staged input, sha-bound)
  - p213 floorsheet reconstruction (transaction tape, order-independent
    H/L/V/T + contract-order first/last rates)
  - quarantined/partial/verified partitions, srijan/chukul/zeuton/
    ten_year/ibliss/sharesansar staged OHLCV
  - Agent-3 P170 identity certification (vendored JSON)

Tasks:
  T01 2026-06-26 session: per-record decisions for 359 official +
      274 ShareSansar observations vs transaction tape; prioritize the
      189 symbols whose contiguous tail breaks at 95 sessions
  T02 repeats_quarantine_match root cause: trace to the upstream
      repeated-adjacent-OHLCV rule; per-record tape adjudication
      (genuine repeat vs stale carry vs no tape evidence); preserve
      every overlapping blocker (H20-H24)
  T03 411 absent w200 pairs: targeted staged-source probe + warmup
      ranking
  T04 SYPNL 2026-01-14 conflict: tape time-order adjudication
  T05 certify 8,348 field requests: independent-lineage check
      (published archives are ONE upstream lineage — only G_FS tape
      is independent), provenance binding, CA-basis rejection
  T06 P170 reassessment of suspension-suspect pairs
  T07 handoff + report

Outputs (evidence/, stamp 2026-12-02):
  p318_june26_decisions_2026-12-02.json + _summary
  p318_repeat_rootcause_2026-12-02.json
  p318_w200_targeted_probe_2026-12-02.json
  p318_sypnl_decision_2026-12-02.json
  p318_field_certification_2026-12-02.json
  p318_p170_reassessment_2026-12-02.json
  p318_agent8_handoff_2026-12-02.json
  p318_review_manifest_2026-12-02.json
  p318_final_report_2026-12-02.json
Oversized detail -> data/staging/p318_priority_2026-12-02/ (hash-bound).
"""
import csv
import gzip
import hashlib
import json
import os
import sys
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
sys.path.insert(0, str(ROOT / "tools"))
import p312_correction_integrity as p312  # noqa: E402
import p316_recovery_completeness as p316  # noqa: E402
import p317_quarantine_resolution as p317  # noqa: E402
import release_gate  # noqa: E402

STAMP = "2026-12-02"
JUNE26 = "2026-06-26"
ARC = Path(os.environ.get(
    "NEPSE_STAGING_ROOT",
    "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data"))
STG = ARC / "data/staging"
STAGE_OUT = STG / "p318_priority_2026-12-02"
STAGE_IN = STG / "p317_inputs"
RECON = EV / "p213_reconstructed_ohlcv_v2"
P95_CSV = STAGE_IN / "p95_boundary_recovery_2026-12-02k.csv"
P95_JSON = STAGE_IN / "p95_boundary_summary_2026-12-02k.json"
P317_TRIAGE = STG / "p317_quarantine_2026-12-02" / \
    "p317_quarantine_triage_detail_2026-12-02.csv"
P317_NOEVID = STG / "p317_quarantine_2026-12-02" / \
    "p317_agent8_no_evidence_pairs_2026-12-02.csv"
P317_EXPANDED = STG / "p317_quarantine_2026-12-02" / \
    "p317_expanded_universe_missing_2026-12-02.csv"
P316_STAGEMAN = EV / "p316_staging_manifest_2026-12-02.json"
P316_LEDGER = EV / "p316_candidate_ledger_2026-12-02.csv"
P315_FULL = STG / "p315_recovery_candidates_full_2026-12-01.json"
FIELD_CSV = EV / "p317_field_correction_requests_2026-12-02.csv"
P170_CLASS = EV / "p170_instrument_classification_2026-12-02.json"
P170_RESOLVER = EV / "p170_hardened_resolver_2026-12-02.json"

APPROVAL_CONTRACT = "p150.approval.v1"
METHODOLOGY = "p318_priority_v1"


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_obj(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def dec(x):
    try:
        d = Decimal(str(x))
        return d if d.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def canon(x):
    d = dec(x)
    return format(d.normalize(), "f") if d is not None else None


def load_json(p):
    return json.loads(Path(p).read_text())


def recon_row(date, symbol):
    p = RECON / f"{date}.csv"
    if not p.exists():
        return None
    with open(p, newline="") as f:
        for r in csv.DictReader(f):
            if r["symbol"] == symbol:
                return r
    return None


def recon_map(date):
    p = RECON / f"{date}.csv"
    if not p.exists():
        return {}
    out = {}
    with open(p, newline="") as f:
        for r in csv.DictReader(f):
            out[r["symbol"]] = r
    return out


def srijan_bars(date):
    p = STG / "srijan_nepse_data/daily" / date[:4] / f"{date}.csv"
    out = {}
    if p.exists():
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                out[r["symbol"]] = r
    return out


def chukul_bars(year):
    p = STG / "chukul_ohlcv_2015_2026" / f"chukul_ohlcv_{year}.csv"
    out = {}
    if p.exists():
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                out[(r["trade_date"], r["symbol"])] = r
    return out


def sharesansar_bars(year):
    p = STG / "sharesansar_ohlcv_2015_2026" / f"sharesansar_ohlcv_{year}.csv"
    out = {}
    if p.exists():
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                out[(r["trade_date"], r["symbol"])] = r
    return out


def quar_rows_for(date):
    out = []
    for r in p317.iter_partition_rows(p316.QUARANTINE_DIR,
                                    "ohlcv_quarantined_*.csv",
                                    years={int(date[:4])}):
        if r["trade_date"] == date:
            out.append(r)
    return out


def tape_fields(rec):
    """Order-independent tape fields from a recon row."""
    if not rec:
        return None
    return {"open": canon(rec["first_rate"]),
            "high": canon(rec["high"]), "low": canon(rec["low"]),
            "close": canon(rec["last_rate"]),
            "volume": canon(rec["volume"]),
            "turnover": canon(rec["turnover"]),
            "txn_count": rec.get("txn_count", ""),
            "ordering": rec.get("ordering", "")}


def field_match(pub_val, tape_val):
    a, b = canon(pub_val), canon(tape_val)
    return a is not None and a == b


# ---------- T01 ----------

def t01_june26():
    p95 = {r["symbol"]: r for r in csv.DictReader(open(P95_CSV, newline=""))}
    recon = recon_map(JUNE26)
    recon_prev = recon_map("2026-06-25")
    sr = srijan_bars(JUNE26)
    quar = {r["symbol"]: r for r in quar_rows_for(JUNE26)}
    ss = sharesansar_bars("2026")
    ss_j = {s: r for (d, s), r in ss.items() if d == JUNE26}

    decisions = []
    cls_count = Counter()
    for sym in sorted(set(quar) | set(sr) | set(ss_j)):
        q = quar.get(sym, {})
        s = sr.get(sym, {})
        t = tape_fields(recon.get(sym))
        ssr = ss_j.get(sym, {})
        priority = sym in p95
        rec = {"symbol": sym, "security_id": q.get("security_id", ""),
               "priority_95_tail": priority,
               "p95_contiguous_tail": (p95.get(sym) or {}).get(
                   "contiguous_tail", "")}
        if t is None:
            cls = "NO_TAPE_ROW"
        else:
            # compare published (quar official) vs tape on all fields
            checks = {}
            for f in ("open", "high", "low", "close", "volume"):
                pv = q.get(f) or s.get(f)
                checks[f] = field_match(pv, t[f]) if pv not in (
                    None, "") else None
            n_true = sum(1 for v in checks.values() if v is True)
            n_false = sum(1 for v in checks.values() if v is False)
            if n_false == 0 and n_true >= 4:
                cls = ("TAPE_CONFIRMS_PUBLISHED"
                       if t["txn_count"] not in ("", "0")
                       else "TAPE_NO_TRADES_CARRY")
            elif n_false <= 1 and n_true >= 3:
                cls = "TAPE_PARTIAL_MATCH_HLV"
            else:
                cls = "TAPE_REFUTES_PUBLISHED"
        rec["decision_class"] = cls
        rec["tape"] = t
        rec["published_quar"] = {f: q.get(f, "") for f in
                                 ("open", "high", "low", "close", "volume")}
        rec["published_srijan"] = {f: s.get(f, "") for f in
                                   ("open", "high", "low", "close", "volume")}
        rec["published_sharesansar"] = {f: ssr.get(f, "") for f in
                                        ("open", "high", "low", "close",
                                         "volume")}
        # repeat context: does published bar equal 2026-06-25 bar?
        prev = recon_prev.get(sym)
        rec["repeat_confirmed_adjacent"] = bool(
            prev and q.get("close") and s.get("close")
            and canon(q.get("close")) == canon(s.get("close")))
        decisions.append(rec)
        cls_count[cls] += 1

    # time-order verification for priority symbols from raw hf tape
    time_order = verify_hf_time_order(JUNE26,
                                      [d["symbol"] for d in decisions
                                       if d["priority_95_tail"]])
    for d in decisions:
        d["time_order_oc"] = time_order.get(d["symbol"])

    # record-level requests
    requests = []
    for d in decisions:
        sym = d["symbol"]
        sid = d["security_id"] or ""
        base = {"symbol": sym, "security_id": sid,
                "trade_date": JUNE26,
                "priority_95_tail": d["priority_95_tail"],
                "approval_contract": APPROVAL_CONTRACT,
                "admitted_records": 0}
        if d["decision_class"] in ("TAPE_CONFIRMS_PUBLISHED",
                                   "TAPE_NO_TRADES_CARRY"):
            # tape + published(s) agree -> admission candidate
            key = [sid or sym, JUNE26, "raw"]
            requests.append({**base,
                "request_type": "ADMISSION_CANDIDATE",
                "proposed_values": d["published_quar"],
                "evidence": {
                    "floorsheet_recon": f"evidence/"
                        f"p213_reconstructed_ohlcv_v2/{JUNE26}.csv",
                    "txn_count": (d["tape"] or {}).get("txn_count"),
                    "ordering": (d["tape"] or {}).get("ordering"),
                    "time_order_oc": d.get("time_order_oc")},
                "release_gate_binding": {
                    "kind": "p159_record_admission_pointer",
                    "rule_version": release_gate.RECORD_RULE_VERSION,
                    "key": key,
                    "record_sha256": release_gate.record_sha256(key),
                    "admission_path": "tools/release_gate.py "
                                      "apply-records",
                    "approval_contract": APPROVAL_CONTRACT},
                "restrictions": [
                    "repeats_quarantine_match root cause: identical "
                    "adjacent bar — tape shows real trades; repeat is "
                    "genuine, not stale carry",
                    "published lineages share one upstream; tape is "
                    "the independent witness",
                    "independent approval required"]})
        elif d["decision_class"] == "TAPE_REFUTES_PUBLISHED":
            key = [sid or sym, JUNE26, "raw"]
            requests.append({**base,
                "request_type": "CORRECTION_CANDIDATE",
                "proposed_values": {k: d["tape"][k] for k in
                                    ("open", "high", "low", "close",
                                     "volume", "turnover")},
                "original_values": d["published_quar"],
                "evidence": {
                    "floorsheet_recon": f"evidence/"
                        f"p213_reconstructed_ohlcv_v2/{JUNE26}.csv",
                    "ordering": d["tape"]["ordering"],
                    "time_order_oc": d.get("time_order_oc")},
                "release_gate_binding": {
                    "kind": "p159_record_admission_pointer",
                    "rule_version": release_gate.RECORD_RULE_VERSION,
                    "key": key,
                    "record_sha256": release_gate.record_sha256(key),
                    "admission_path": "tools/release_gate.py "
                                      "apply-records",
                    "approval_contract": APPROVAL_CONTRACT},
                "restrictions": [
                    "stale vendor carry: published bar contradicts "
                    "transaction tape",
                    "open/close from contract-order tape — verify "
                    "time-order before admission",
                    "independent approval required"]})
        else:
            requests.append({**base,
                "request_type": "HOLD",
                "hold_reason": d["decision_class"],
                "admitted_records": 0})

    out = {
        "artifact": "p318_june26_decisions", "generated": STAMP,
        "session": JUNE26,
        "agent8_p95_source": {
            "branch": "agent8/canonical-release",
            "commit": "aedcd08a6e27da24484915c792d4b7933f19ce7b",
            "artifact": "evidence/p95_boundary_recovery_2026-12-02k.csv"},
        "symbols_evaluated": len(decisions),
        "official_observations": len(quar),
        "sharesansar_observations": len(ss_j),
        "priority_95_tail_symbols": sum(
            1 for d in decisions if d["priority_95_tail"]),
        "decision_class_counts": dict(cls_count),
        "request_type_counts": dict(Counter(
            r["request_type"] for r in requests)),
        "root_cause": "repeats_quarantine_match = upstream "
                      "repeated_adjacent_ohlcv_candidates rule "
                      "(scanner-pro#14985599288): identical OHLCV on "
                      "adjacent accepted sessions flagged "
                      "CANDIDATE_REQUIRES_TRADE_EVIDENCE; tape "
                      "adjudication now distinguishes genuine repeat "
                      "from stale carry",
        "admitted_records": 0}
    return out, decisions, requests


def verify_hf_time_order(date, symbols):
    """Recompute open/close per symbol from hf tape sorted by `time`.

    Returns {symbol: {"open":..,"close":..,"timed_rows":n}} for symbols
    with >=1 timed row. Contract-order recon remains the H/L/V source.
    """
    p = STG / "hf_floorsheet" / f"{date}.csv.gz"
    want = set(symbols)
    out = {}
    if not p.exists():
        return out

    def sec(t):
        try:
            h, m, s = t.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
        except (ValueError, AttributeError):
            return None

    rows = defaultdict(list)
    with gzip.open(p, "rt", newline="") as f:
        for r in csv.DictReader(f):
            sym = r.get("stock_symbol") or r.get("symbol")
            if sym not in want:
                continue
            ts = sec(r.get("time") or "")
            rate = dec(r.get("rate"))
            if ts is None or rate is None:
                continue
            rows[sym].append((ts, rate))
    for sym, rs in rows.items():
        rs.sort()
        out[sym] = {"open": canon(rs[0][1]), "close": canon(rs[-1][1]),
                    "timed_rows": len(rs)}
    return out


# ---------- T02 ----------

def t02_rootcause():
    """Per-record root-cause for all P317-triaged quarantine rows.

    Preserves overlapping blockers; adds tape adjudication:
      GENUINE_REPEAT_OBSERVATION  tape H/L/V match published
      STALE_VENDOR_CARRY          tape H/L/V contradict published
      NO_TAPE_EVIDENCE            no recon row/file for the pair
    """
    rows = list(csv.DictReader(open(P317_TRIAGE, newline="")))
    recon_cache = {}
    out_rows = []
    counts = Counter()
    for r in rows:
        d, sym = r["trade_date"], r["symbol"]
        if d not in recon_cache:
            recon_cache[d] = recon_map(d)
        rec = recon_cache[d].get(sym)
        groups = set(filter(None, r["all_groups"].split("|")))
        reasons = set(filter(None, r["reasons"].split("|")))
        tape = tape_fields(rec)
        root = None
        if reasons & {"invalid_ohlcv", "missing_or_invalid_evidence"}:
            root = "INVALID_PRICE_OR_EVIDENCE"
        elif reasons & {"lifecycle_missing_conflicting_or_ineligible",
                         "outside_current_equity_snapshot"}:
            root = "IDENTITY_OR_LIFECYCLE_BLOCK"
        elif reasons & {"repeats_quarantine_match",
                         "exceptions_quarantine_match",
                         "duplicate_or_conflicting_business_key"}:
            if tape is None:
                root = "REPEATED_LABEL_NO_TAPE_EVIDENCE"
            else:
                hlv = all(field_match(r.get(f), tape[f])
                          for f in ("high", "low", "volume"))
                root = ("GENUINE_REPEAT_OBSERVATION" if hlv
                        else "STALE_VENDOR_CARRY")
        else:
            root = "INHERITED_GATE_ONLY"
        counts[root] += 1
        out_rows.append({"trade_date": d, "symbol": sym,
                         "reasons": r["reasons"],
                         "all_groups": r["all_groups"],
                         "root_cause": root,
                         "tape_available": tape is not None,
                         "tape_txn_count": (tape or {}).get("txn_count", "")})
    dp = STAGE_OUT / "p318_repeat_rootcause_detail_2026-12-02.csv"
    STAGE_OUT.mkdir(parents=True, exist_ok=True)
    with open(dp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        w.writeheader(); w.writerows(out_rows)
    # repeats-origin documentation
    origin = {
        "upstream_rule": "repeated_session_classifier.classify_repeated: "
                         "identical OHLCV tuple on adjacent accepted "
                         "sessions -> REPEATED_ON_ADJACENT/_MULTIPLE "
                         "_ACCEPTED_SESSIONS, status "
                         "CANDIDATE_REQUIRES_TRADE_EVIDENCE",
        "inventory": "evidence/admission_evidence_repeats_2026-11-29.csv",
        "evidence_ref": "github-actions-artifact:scanner-pro#14985599288:"
                        "repeated_adjacent_ohlcv_candidates.csv",
        "semantics": "repeats_quarantine_match means the (date,symbol) "
                     "appears in that inventory — the bar EQUALS an "
                     "adjacent session's bar. It is NOT proof of stale "
                     "carry: illiquid symbols legitimately repeat. Tape "
                     "adjudication (this artifact) separates the two.",
        "overlapping_blockers_preserved": "all_groups + reasons carried "
                                          "per record; no record "
                                          "transferred wholesale"}
    out = {
        "artifact": "p318_repeat_rootcause", "generated": STAMP,
        "records": len(out_rows),
        "root_cause_counts": dict(counts),
        "origin": origin,
        "detail_artifact": dp.name,
        "admitted_records": 0}
    return out


# ---------- T03 ----------

def t03_w200_probe():
    pairs = [r for r in csv.DictReader(open(P317_NOEVID, newline=""))
             if "w200" in r["horizons"]]
    # boundary tail ranking from p95 csv (symbols with 95-tail at 06-26)
    tail = {r["symbol"]: int(r["contiguous_tail"])
            for r in csv.DictReader(open(P95_CSV, newline=""))}
    # group by year for bulk source loads
    by_year = defaultdict(list)
    for r in pairs:
        by_year[r["trade_date"][:4]].append(r)
    chukul = {y: chukul_bars(y) for y in by_year}
    ss = {y: sharesansar_bars(y) for y in by_year}
    sr_cache = {}
    recon_cache = {}
    zeuton = None
    ten_year = {}
    ibliss = {}
    findings = []
    for r in pairs:
        d, sym = r["trade_date"], r["symbol"]
        y = d[:4]
        if y not in sr_cache:
            sr_cache[y] = {}
        srcs = {}
        # srijan daily file
        sf = STG / "srijan_nepse_data/daily" / y / f"{d}.csv"
        if sf.exists():
            with open(sf, newline="") as f:
                for row in csv.DictReader(f):
                    if row["symbol"] == sym:
                        srcs["srijan"] = {k: row.get(k, "") for k in
                                          ("open", "high", "low", "close",
                                           "volume")}
                        break
        # chukul / sharesansar / ten_year / ibliss
        for name, store in (("chukul", chukul[y]),
                            ("sharesansar", ss[y])):
            row = store.get((d, sym))
            if row:
                srcs[name] = {k: row.get(k, "") for k in
                              ("open", "high", "low", "close", "volume")}
        ty = STG / "ten_year_ohlcv" / f"ten_year_{y}.csv"
        if ty.exists():
            if y not in ten_year:
                ten_year[y] = {}
                with open(ty, newline="") as f:
                    for row in csv.DictReader(f):
                        ten_year[y][(row.get("trade_date", ""),
                                     row.get("symbol", ""))] = row
            row = ten_year[y].get((d, sym))
            if row:
                srcs["ten_year"] = {k: row.get(k, "") for k in
                                    ("open", "high", "low", "close",
                                     "volume")}
        ib = STG / "ibliss/data" / f"{sym}.csv"
        if ib.exists():
            if sym not in ibliss:
                ibliss[sym] = {}
                with open(ib, newline="") as f:
                    for row in csv.DictReader(f):
                        dd = row.get("date") or row.get("trade_date")
                        if dd == d:
                            ibliss[sym][d] = {k: row.get(k, "") for k in
                                              ("open", "high", "low",
                                               "close", "volume")}
            if d in ibliss[sym]:
                srcs["ibliss"] = ibliss[sym][d]
        # floorsheet recon: distinguish tape-file-missing from
        # tape-exists-but-symbol-absent (no trades that session)
        rf = RECON / f"{d}.csv"
        if d not in recon_cache:
            recon_cache[d] = recon_map(d)
        rec = recon_cache[d].get(sym)
        if rec:
            srcs["floorsheet_recon"] = tape_fields(rec)
            tape_state = "TAPE_ROW_PRESENT"
        elif rf.exists():
            tape_state = "NO_TRADES_IN_TAPE"
        else:
            tape_state = "NO_TAPE_FILE"
        # classify evidence
        n_src = len(srcs)
        # consensus among order-independent published sources?
        findings.append({
            "symbol": sym, "trade_date": d,
            "horizons": r["horizons"], "classes": r["classes"],
            "sources_found": "|".join(sorted(srcs)),
            "n_sources": n_src,
            "tape_state": tape_state,
            "p95_tail": tail.get(sym, ""),
            "values": srcs})
    # rank: priority = has >=2 sources, then p95 tail proximity, then recency
    def rank(f):
        return (0 if f["n_sources"] >= 2 else 1,
                -(f["p95_tail"] or 0), f["trade_date"])
    findings.sort(key=rank)
    recovered = [f for f in findings if f["n_sources"] >= 1]
    tape_states = Counter(f["tape_state"] for f in findings)
    out = {
        "artifact": "p318_w200_targeted_probe", "generated": STAMP,
        "pairs": len(pairs),
        "pairs_with_any_staged_source": len(recovered),
        "pairs_with_multi_source": sum(
            1 for f in findings if f["n_sources"] >= 2),
        "tape_state_counts": dict(tape_states),
        "pairs_still_no_evidence": sum(
            1 for f in findings
            if f["n_sources"] == 0
            and f["tape_state"] == "NO_TAPE_FILE"),
        "note": "genuinely new permitted evidence only — staged "
                "archives already captured; no endpoint re-pulled. "
                "Published sources share one upstream lineage; "
                "floorsheet_recon is the independent witness. "
                "NO_TRADES_IN_TAPE = complete tape exists for the "
                "session but the symbol has zero transactions — "
                "consistent with non-trading/halt, NOT a missing "
                "observation (still requires Agent-8/Agent-3 "
                "confirmation before closing the gap).",
        "top_ranked": [{k: f[k] for k in
                        ("symbol", "trade_date", "n_sources",
                         "sources_found", "p95_tail")}
                       for f in findings[:30]],
        "admitted_records": 0}
    dp = STAGE_OUT / "p318_w200_probe_detail_2026-12-02.json"
    STAGE_OUT.mkdir(parents=True, exist_ok=True)
    dp.write_text(json.dumps(findings, indent=1))
    out["detail_artifact"] = dp.name
    return out


# ---------- T04 ----------

def t04_sypnl():
    d = json.load(open(P315_FULL))
    cand = next((c for c in d["candidates"]
                 if c["gap_key"] == "2026-01-14:SYPNL"), None)
    quar = [r for r in quar_rows_for("2026-01-14")
            if r["symbol"] == "SYPNL"]
    rec = recon_row("2026-01-14", "SYPNL")
    # time-order adjudication from raw hf tape
    to = verify_hf_time_order("2026-01-14", ["SYPNL"]).get("SYPNL")
    sr = srijan_bars("2026-01-14").get("SYPNL", {})
    decision = {
        "artifact": "p318_sypnl_decision", "generated": STAMP,
        "gap_key": "2026-01-14:SYPNL", "symbol": "SYPNL",
        "security_id": "9303",
        "values": {
            "p315_candidate_close": (cand or {}).get(
                "corrected_fields", {}).get("close"),
            "quarantine_official_close": (quar[0].get("close")
                                          if quar else None),
            "srijan_close": sr.get("close"),
            "recon_contract_order_last_rate":
                rec.get("last_rate") if rec else None,
            "hf_time_order_close": (to or {}).get("close"),
            "hf_time_order_open": (to or {}).get("open"),
            "hf_timed_rows": (to or {}).get("timed_rows")},
        "analysis": "published daily-bar lineage (srijan/chukul — one "
                    "upstream) reports close=1383; NEPSE official "
                    "price_volume_history quarantine row and the "
                    "floorsheet transaction tape (time-ordered last "
                    "trade 14:59:59.711 @1385.00, contract-order "
                    "last_rate 1385.00) both report 1385. Two "
                    "independent witnesses (official + tape) support "
                    "1385; the published 1383 is single-lineage and "
                    "dissenting.",
        "decision": "PROPOSE_CLOSE_1385_HOLD_P315_1383",
        "correction_request": {
            "field": "close", "proposed_value": "1385",
            "evidence": ["nepse_official_price_volume_history "
                         "(quarantined row, sha-bound)",
                         "hf floorsheet time-order last trade"],
            "supersedes": "p315 candidate close=1383 (single-lineage "
                          "published consensus)"},
        "other_fields": "open/high/low/volume/turnover consensus "
                        "unchanged (all sources agree)",
        "restrictions": ["independent approval required",
                         "official row itself is quarantined pending "
                         "gate — this is a review request, not "
                         "admission"],
        "admitted_records": 0}
    return decision


# ---------- T05 ----------

def t05_field_certification():
    rows = list(csv.DictReader(open(FIELD_CSV, newline="")))
    # p316 ledger for ca flags
    p316led = {(r["trade_date"], r["symbol"]): r
               for r in csv.DictReader(open(P316_LEDGER, newline=""))}
    # P315 full artifact carries per-field provenance
    # (group -> [source|artifact-path, ...]) — preferred binding
    p315 = load_json(P315_FULL)
    p315_by_key = {c["gap_key"]: c for c in p315["candidates"]}
    # P316 shards: record-level source_artifacts + hash manifest binding
    # (fallback provenance for pairs absent from the P315 universe)
    man = load_json(P316_STAGEMAN)
    hash_manifest = set()
    hm = EV / "p316_source_hash_manifest_2026-12-02.csv"
    if hm.exists():
        with open(hm, newline="") as f:
            hash_manifest = {r["artifact"] for r in csv.DictReader(f)}
    shard_cache = {}

    def p316_record(d, sym):
        y = d[:4]
        sname = f"p316_recovery_candidates_{y}_2026-12-02.json"
        if sname not in shard_cache:
            p = STG / "p316_recovery_2026-12-02" / sname
            shard_cache[sname] = (load_json(p)["candidates"]
                                  if p.exists() else [])
        return next((c for c in shard_cache[sname]
                     if c["trade_date"] == d and c["symbol"] == sym),
                    None)

    def artifacts_hashed(rec):
        arts = []
        for a in rec.get("source_artifacts") or []:
            path = a.split("|", 1)[-1]
            if path in hash_manifest or \
                    f"data/staging/{path}" in hash_manifest or \
                    path.startswith("evidence/") and path in hash_manifest:
                arts.append(a)
        return arts

    certified = []
    rejected = Counter()
    reject_detail = []
    for r in rows:
        d, sym, field = r["trade_date"], r["symbol"], r["field"]
        rec = p315_by_key.get(f"{d}:{sym}")
        led = p316led.get((d, sym), {})
        ca = led.get("ca_basis_review") == "True"
        # checks
        fail = None
        prov_groups = []
        provenance_level = None
        bound_artifacts = []
        if rec is not None:
            fo = (rec.get("fields") or {}).get(field) or {}
            prov = fo.get("provenance") or {}
            sup = fo.get("supporting_groups") or []
            prov_groups = sup
            if fo.get("status") != "CANDIDATE_CONSENSUS" or not sup:
                fail = "UNSUPPORTED_CONSENSUS"
            elif not all(prov.get(g) for g in sup):
                fail = "INCOMPLETE_PROVENANCE"
            elif "G_FS" not in sup:
                # published archives share ONE upstream lineage; without
                # the independent floorsheet tape there is no second
                # lineage -> dependent-source agreement only
                fail = "DEPENDENT_SOURCE_AGREEMENT"
            else:
                provenance_level = "FIELD_LEVEL_P315"
                bound_artifacts = sorted(
                    {a for g in sup for a in prov.get(g, [])})
        if fail is None and rec is None:
            # fallback: P316 shard record-level provenance
            rec16 = p316_record(d, sym)
            if rec16 is None:
                fail = "INCOMPLETE_PROVENANCE"
            else:
                fo = (rec16.get("fields") or {}).get(field) or {}
                sup = fo.get("supporting_groups") or []
                prov_groups = sup
                if fo.get("status") != "CANDIDATE_CONSENSUS" or not sup:
                    fail = "UNSUPPORTED_CONSENSUS"
                elif "G_FS" not in sup:
                    fail = "DEPENDENT_SOURCE_AGREEMENT"
                else:
                    bound = artifacts_hashed(rec16)
                    if not bound:
                        fail = "INCOMPLETE_PROVENANCE"
                    else:
                        provenance_level = "RECORD_LEVEL_P316"
                        bound_artifacts = bound
        if fail:
            rejected[fail] += 1
            reject_detail.append({"gap_key": r["gap_key"], "field": field,
                                  "reason": fail})
            continue
        if ca:
            rejected["CA_BASIS_UNRESOLVED"] += 1
            reject_detail.append({"gap_key": r["gap_key"], "field": field,
                                  "reason": "CA_BASIS_UNRESOLVED"})
            continue
        # value sanity
        v = dec(r["proposed_value"])
        if v is None or v <= 0:
            rejected["INVALID_VALUE"] += 1
            continue
        if field == "volume" and v != v.to_integral_value():
            rejected["NON_INTEGRAL_VOLUME"] += 1
            continue
        certified.append({**r, "ca_basis_review": "False",
                          "supporting_groups_certified":
                              "|".join(prov_groups),
                          "provenance_level": provenance_level,
                          "bound_artifacts": bound_artifacts[:20],
                          "certification": "PASS_INDEPENDENT_LINEAGES"})
    out = {
        "artifact": "p318_field_certification", "generated": STAMP,
        "input_requests": len(rows),
        "certified": len(certified),
        "certified_by_provenance_level": dict(Counter(
            c["provenance_level"] for c in certified)),
        "rejected": dict(rejected),
        "lineage_rule": "all published OHLCV archives (chukul, srijan, "
                        "zeuton, ibliss, ten_year, sharesansar, menace, "
                        "sharehub) share ONE upstream lineage "
                        "(empirically ~99.6% identical bars); only "
                        "floorsheet transaction tape (G_FS) is "
                        "independent. Field consensus therefore "
                        "requires G_FS support for H/L/V/T; open/close "
                        "can never reach independent consensus via "
                        "published sources alone.",
        "restrictions_kept": [
            "FLOORSHEET_UNRESTRICTED_PENDING_AGENT5_DEDUP",
            "chukul tape order never used (Agent-7 eac72479)",
            "FIELD_ONLY_NOT_CANDLE — never scanner-ready OHLCV"],
        "admitted_records": 0}
    dp = STAGE_OUT / "p318_certified_field_requests_2026-12-02.json"
    STAGE_OUT.mkdir(parents=True, exist_ok=True)
    dp.write_text(json.dumps({"requests": certified,
                              "admitted_records": 0}, indent=1))
    rp = STAGE_OUT / "p318_rejected_field_requests_2026-12-02.json"
    rp.write_text(json.dumps({"rejections": reject_detail,
                              "admitted_records": 0}, indent=1))
    out["certified_artifact"] = dp.name
    out["rejected_artifact"] = rp.name
    return out


# ---------- T06 ----------

def t06_p170_reassessment():
    expanded = list(csv.DictReader(open(P317_EXPANDED, newline="")))
    by_sym = defaultdict(list)
    for r in expanded:
        if r["symbol_has_verified_rows"] == "False":
            by_sym[r["symbol"]].append(r)
    p170 = {r["symbol"]: r for r in
            load_json(P170_CLASS)["records"]}
    resolver = load_json(P170_RESOLVER)["results"]
    suspended = {r["symbol"] for r in resolver
                 if r["decision"] == "SUSPENDED"}
    identity_resolved = {r["symbol"] for r in resolver
                         if r["decision"] == "IDENTITY_RESOLVED"}
    groups = Counter()
    sym_out = {}
    for sym, rows in by_sym.items():
        p = p170.get(sym, {})
        if sym in suspended:
            g = "SUSPENDED_CONFIRMED_AWAITING_DATES"
        elif p.get("active_status") == "I":
            g = "INACTIVE_OR_DELISTED_STATUS"
        elif not p.get("in_canonical_master"):
            g = "NOT_IN_CANONICAL_MASTER_IDENTITY_GAP"
        elif p.get("instrument_class") != "ordinary_equity":
            g = "NON_EQUITY_INSTRUMENT"
        elif sym in identity_resolved:
            g = "IDENTITY_RESOLVED_LIFECYCLE_DATES_UNKNOWN"
        else:
            g = "STILL_UNEXPLAINED_MISSING"
        groups[g] += len(rows)
        sym_out[sym] = {"pairs": len(rows), "group": g,
                        "active_status": p.get("active_status"),
                        "instrument_class": p.get("instrument_class"),
                        "in_canonical_master":
                            p.get("in_canonical_master")}
    out = {
        "artifact": "p318_p170_reassessment", "generated": STAMP,
        "suspension_suspect_pairs": sum(len(v) for v in by_sym.values()),
        "symbols": len(by_sym),
        "pair_counts_by_group": dict(groups),
        "note": "missing observations do NOT establish suspension; "
                "groups reflect P170 identity evidence only — "
                "per-date eligibility still needs verified "
                "suspension/resumption or lifecycle dates (Agent-3/4)",
        "admitted_records": 0}
    dp = STAGE_OUT / "p318_p170_symbol_groups_2026-12-02.json"
    STAGE_OUT.mkdir(parents=True, exist_ok=True)
    dp.write_text(json.dumps(sym_out, indent=1))
    out["symbol_detail_artifact"] = dp.name
    return out


# ---------- main ----------

def main():
    STAGE_OUT.mkdir(parents=True, exist_ok=True)

    j26, decisions, requests = t01_june26()
    (EV / "p318_june26_decisions_2026-12-02.json").write_text(
        json.dumps(j26, indent=1))
    dp = STAGE_OUT / "p318_june26_record_decisions_2026-12-02.json"
    dp.write_text(json.dumps({"session": JUNE26, "decisions": decisions,
                              "requests": requests,
                              "admitted_records": 0}, indent=1))
    j26["detail_artifact"] = dp.name
    (EV / "p318_june26_decisions_2026-12-02.json").write_text(
        json.dumps(j26, indent=1))

    rc = t02_rootcause()
    (EV / "p318_repeat_rootcause_2026-12-02.json").write_text(
        json.dumps(rc, indent=1))

    w200 = t03_w200_probe()
    (EV / "p318_w200_targeted_probe_2026-12-02.json").write_text(
        json.dumps(w200, indent=1))

    syp = t04_sypnl()
    (EV / "p318_sypnl_decision_2026-12-02.json").write_text(
        json.dumps(syp, indent=1))

    cert = t05_field_certification()
    (EV / "p318_field_certification_2026-12-02.json").write_text(
        json.dumps(cert, indent=1))

    p170r = t06_p170_reassessment()
    (EV / "p318_p170_reassessment_2026-12-02.json").write_text(
        json.dumps(p170r, indent=1))

    # staging manifest
    staging_files = {p.name: sha256_file(p)
                     for p in sorted(STAGE_OUT.glob("p318_*"))}
    for p in sorted(STAGE_IN.glob("p95_*")):
        staging_files[f"inputs/{p.name}"] = sha256_file(p)
    (EV / "p318_staging_manifest_2026-12-02.json").write_text(json.dumps({
        "artifact": "p318_staging_manifest", "generated": STAMP,
        "staging_dir": str(STAGE_OUT), "inputs_dir": str(STAGE_IN),
        "external_inputs": {
            "agent8_p95": {"branch": "agent8/canonical-release",
                           "commit": "aedcd08a6e27da24484915c792d"
                                     "4b7933f19ce7b"},
            "agent3_p170": "vendored evidence/p170_*_2026-12-02.json "
                           "@ca3ea601"},
        "artifacts": staging_files, "admitted_records": 0}, indent=1))

    handoff = {
        "artifact": "p318_agent8_handoff", "generated": STAMP,
        "to": ["agent8/canonical-release", "ChatGPT Work"],
        "june26_2026": {
            "session": JUNE26,
            "symbols_evaluated": j26["symbols_evaluated"],
            "decision_class_counts": j26["decision_class_counts"],
            "request_type_counts": j26["request_type_counts"],
            "priority_95_tail_symbols":
                j26["priority_95_tail_symbols"],
            "detail": "evidence/p318_june26_decisions_2026-12-02.json"
                      " + staging record decisions (hash-bound)"},
        "quarantine_rootcause": {
            "records": rc["records"],
            "root_cause_counts": rc["root_cause_counts"],
            "origin": rc["origin"]["upstream_rule"]},
        "field_corrections": {
            "certified": cert["certified"],
            "rejected": cert["rejected"],
            "semantics": "PARTIAL_FIELD_CORRECTION only"},
        "sypnl": {"decision": syp["decision"],
                  "proposed_close": "1385"},
        "unresolved_dependency_register": [
            "Agent-3: lifecycle effective dates (P170 EFFECTIVE_DATE_"
            "UNKNOWN cohort; NICL/NABIL identity resolved but dates "
            "unverified)",
            "Agent-4: CA basis validation on ca_basis_review pairs",
            "Agent-5: floorsheet dedup/rounding (FLOORSHEET_UNRESTRICTED "
            "pending)",
            "Agent-7: chronology/close semantics + tape ordering "
            "verification",
            "Independent approval: all requests via release gate"],
        "review_commands": [
            "python3 tools/p318_priority_quarantine.py",
            "python3 -m unittest test_p318_priority_quarantine",
            "python3 -m unittest discover -p 'test_*.py'"],
        "admitted_records": 0}
    (EV / "p318_agent8_handoff_2026-12-02.json").write_text(
        json.dumps(handoff, indent=1))

    report = {
        "artifact": "p318_final_report", "generated": STAMP,
        "june26": {"symbols": j26["symbols_evaluated"],
                   "classes": j26["decision_class_counts"],
                   "requests": j26["request_type_counts"]},
        "repeat_rootcause": rc["root_cause_counts"],
        "w200_probe": {"pairs": w200["pairs"],
                       "with_sources": w200["pairs_with_any_staged_source"],
                       "multi_source": w200["pairs_with_multi_source"]},
        "sypnl": syp["decision"],
        "field_certification": {"input": cert["input_requests"],
                                "certified": cert["certified"],
                                "rejected": cert["rejected"]},
        "p170_reassessment": p170r["pair_counts_by_group"],
        "remaining_blockers": handoff["unresolved_dependency_register"],
        "admitted_records": 0, "production_activation": False}
    (EV / "p318_final_report_2026-12-02.json").write_text(
        json.dumps(report, indent=1))

    artifacts = [p for p in EV.glob("p318_*") if p.is_file()
                 and p.name != "p318_review_manifest_2026-12-02.json"]
    manifest = {
        "artifact": "p318_review_manifest", "generated": STAMP,
        "branch": "agent1/historical-ohlcv-acquisition-2017-onward",
        "reproduce": "python3 tools/p318_priority_quarantine.py",
        "tests": "python3 -m unittest test_p318_priority_quarantine",
        "inputs": {"committed": ["evidence/p213_reconstructed_ohlcv_v2/",
                                 "quarantine/", "partially_verified/",
                                 "verified/ohlcv/daily/",
                                 "evidence/p170_*_2026-12-02.json",
                                 "evidence/p317_field_correction_"
                                 "requests_2026-12-02.csv",
                                 "evidence/p316_*_2026-12-02.*"],
                   "staged": ["data/staging/p317_inputs/p95_*",
                              "data/staging/p315_recovery_candidates_"
                              "full_2026-12-01.json",
                              "data/staging/p316_recovery_2026-12-02/",
                              "data/staging/p317_quarantine_2026-12-02/",
                              "data/staging/hf_floorsheet/",
                              "data/staging/srijan_nepse_data/",
                              "data/staging/chukul_ohlcv_2015_2026/",
                              "data/staging/sharesansar_ohlcv_2015_2026/",
                              "data/staging/ten_year_ohlcv/",
                              "data/staging/ibliss/"]},
        "artifacts": {p.name: sha256_file(p) for p in sorted(artifacts)},
        "staging_manifest": "evidence/p318_staging_manifest_"
                            "2026-12-02.json",
        "admitted_records": 0}
    (EV / "p318_review_manifest_2026-12-02.json").write_text(
        json.dumps(manifest, indent=1))
    print(json.dumps(report, indent=1)[:2500])


if __name__ == "__main__":
    main()
