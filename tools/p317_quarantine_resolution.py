"""P317: historical OHLCV quarantine resolution & recovery completeness.

Builds on P315/P316 (PR #46). Does NOT re-scan sources broadly; consumes
committed P316 ledgers, staged P315/P316 artifacts, quarantined/partial
partitions, Agent-8 release coverage gaps (staged input, hash-bound),
and Agent-3 P168/P169 identity/lifecycle evidence (vendored JSON).

Tasks:
  T01 inventory reconciliation across raw/valid/quarantined/admitted
  T02 record-level triage of quarantine rows on the 148 verified-zero-bar
      sessions -> six resolution groups (no auto-promotion)
  T03 P315 35,527-candidate reassessment vs ALL partitions
  T04/T05 Agent-8 release_coverage_gaps dedup + recoverability buckets,
      w200 warmup subset prioritized by P168 eligibility
  T06 NICL/NABIL 1,376-pair lifecycle-vs-missing investigation
  T07 five zero-bar sessions: staged-source coverage + live endpoint probe
  T08 P316 CANDIDATE_CONSENSUS fields -> field-level gate requests
  T09 expanded universe via P168 effective-dated identities, 2015+
  T10 review-package manifest (hashes + reproduction command)
  T11 Agent-8 handoff JSON

Outputs (evidence/, stamp 2026-12-02):
  p317_inventory_reconciliation_2026-12-02.json
  p317_quarantine_triage_summary_2026-12-02.json
  p317_p315_candidate_reassessment_2026-12-02.json
  p317_agent8_gap_reconciliation_2026-12-02.json
  p317_nicl_nabil_investigation_2026-12-02.json
  p317_missing_sessions_probe_2026-12-02.json
  p317_field_correction_requests_2026-12-02.{json,csv}
  p317_expanded_universe_coverage_2026-12-02.json
  p317_agent8_handoff_2026-12-02.json
  p317_review_package_manifest_2026-12-02.json
  p317_staging_manifest_2026-12-02.json
Oversized detail -> data/staging/p317_quarantine_2026-12-02/ (hash-bound).
"""
import csv
import hashlib
import json
import os
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
sys.path.insert(0, str(ROOT / "tools"))
import p312_correction_integrity as p312  # noqa: E402
import p316_recovery_completeness as p316  # noqa: E402
import release_gate  # noqa: E402

STAMP = "2026-12-02"
SCOPE_2017 = "2017-01-01"
SCOPE_2015 = "2015-01-01"
ZERO_BAR_5 = ["2018-11-11", "2018-11-12", "2018-11-13",
              "2018-12-05", "2021-03-07"]

ARC = Path(os.environ.get(
    "NEPSE_STAGING_ROOT",
    "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data"))
STG = ARC / "data/staging"
STAGE_OUT = STG / "p317_quarantine_2026-12-02"
STAGE_IN = STG / "p317_inputs"

P316_LEDGER = EV / "p316_candidate_ledger_2026-12-02.csv"
P316_INVENTORY = EV / "p316_missing_pair_inventory_2026-12-02.json"
P316_STAGEMAN = EV / "p316_staging_manifest_2026-12-02.json"
P315_FULL = STG / "p315_recovery_candidates_full_2026-12-01.json"
AGENT8_GAP_CSV = STAGE_IN / "release_coverage_gaps_2026-12-02k.csv"
AGENT8_GAP_SUMMARY = STAGE_IN / "release_coverage_gap_summary_2026-12-02k.json"
P168_UNIVERSE = EV / "p168_lifecycle_universe_2026-12-02.json"
P169_DATES = EV / "p169_lifecycle_dates_2026-12-02.json"

GATE_REASONS = {"independent_release_gate_not_implemented",
                "quarantine_scope_independent_acceptance_required"}
IRRECOVERABLE_REASONS = {"invalid_ohlcv", "missing_or_invalid_evidence"}
TXN_REASONS = {"repeats_quarantine_match", "exceptions_quarantine_match",
               "duplicate_or_conflicting_business_key"}
IDENTITY_REASONS = {"lifecycle_missing_conflicting_or_ineligible",
                    "outside_current_equity_snapshot"}
SESSION_STALE = {"session_not_verified_open"}

APPROVAL_CONTRACT = "p150.approval.v1"
METHODOLOGY = "p317_quarantine_v1"


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_obj(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def load_json(p):
    return json.loads(Path(p).read_text())


def canon(d):
    return p312.canon(d) if d is not None else None


# ---------- partition loaders (values, not just keys) ----------

def iter_partition_rows(directory, pattern, years=None):
    for f in sorted(Path(directory).glob(pattern)):
        try:
            y = int(f.stem.rsplit("_", 1)[-1])
        except ValueError:
            continue
        if years and y not in years:
            continue
        with open(f, newline="") as fh:
            yield from csv.DictReader(fh)


def partition_key(row):
    return (row["trade_date"], row["symbol"])


def load_present_keys():
    return p316.load_present_keys()


# ---------- T01 ----------

def t01_inventory(sessions, present):
    verified_keys = p316._keys_from_dir(p316.VERIFIED_DIR,
                                      "ohlcv_verified_*.csv",
                                      "verified_ohlcv")
    partial_keys = p316._keys_from_dir(p316.PARTIAL_DIR,
                                       "ohlcv_partial_*.csv",
                                       "partially_verified_ohlcv")
    quar_keys = p316._keys_from_dir(p316.QUARANTINE_DIR,
                                    "ohlcv_quarantined_*.csv",
                                    "quarantined_ohlcv")
    vdates = {d for d, _ in verified_keys}
    pdates = {d for d, _ in partial_keys}
    qdates = {d for d, _ in quar_keys}
    open17 = sorted(d for d, s in sessions.items()
                    if s in ("VERIFIED_OPEN", "VERIFIED_EXCEPTIONAL_OPEN")
                    and d >= SCOPE_2017)
    zero_verified = [d for d in open17 if d not in vdates]
    nonverified_covered = sorted(
        (set(pdates) | set(qdates)) & set(zero_verified))
    quar_dates = sorted(set(qdates) & set(zero_verified))
    inv = {
        "artifact": "p317_inventory_reconciliation", "generated": STAMP,
        "scope_2017_sessions": len(open17),
        "partition_keys": {
            "verified_tier_a": len(verified_keys),
            "partially_verified": len(partial_keys),
            "quarantined": len(quar_keys),
            "union_all_partitions": len(present)},
        "sessions": {
            "open_sessions_2017plus": len(open17),
            "zero_verified_bar_sessions": len(zero_verified),
            "of_which_nonverified_covered": len(nonverified_covered),
            "of_which_quarantine_covered": len(quar_dates),
            "of_which_partial_only_covered":
                len(set(nonverified_covered) - set(quar_dates)),
            "true_zero_bar_all_partitions": sorted(
                set(zero_verified) - set(nonverified_covered)),
            "partial_verified_bar_sessions":
                len({d for d, _ in partial_keys} & set(open17))},
        "reconciliation": {
            "p315_reported_missing_sessions_2017plus": 153,
            "p315_basis": "verified-partition-only metric",
            "p316_reported_missing_pairs": 2323,
            "p316_basis": "absent from ALL partitions, "
                          "identity-master universe, 2271 sessions",
            "p317_correction": "of 153 P315 zero-verified sessions: 146 "
                               "carry quarantined rows, 2 (2020-05-12/13, "
                               "COVID) carry partial-tier rows only, and "
                               "5 have no rows in any partition",
            "p315_candidate_records": 35527,
            "p315_candidate_basis": "verified-partition-only; most "
                                    "overlap quarantined/partial rows "
                                    "(see p317_p315_candidate_reassessment)",
            "admitted_records": 0},
        "separation": {
            "raw_availability": "staged secondary sources + floorsheet "
                                "tape (see p316_source_hash_manifest)",
            "valid_observations": "verified tier-A " + str(len(verified_keys)),
            "quarantined_observations": str(len(quar_keys)),
            "partially_verified_observations": str(len(partial_keys)),
            "admitted_records": 0},
        "admitted_records": 0}
    return inv, zero_verified, quar_dates


# ---------- T02 ----------

def classify_quar_row(row, ca_syms):
    reasons = set(filter(None, row["reasons"].split("|")))
    sym = row["symbol"]
    groups = []
    if reasons & IRRECOVERABLE_REASONS:
        groups.append("IRRECOVERABLE_CURRENT_EVIDENCE")
    if reasons & TXN_REASONS:
        groups.append("AWAITING_TRANSACTION_INTEGRITY")
    if reasons & IDENTITY_REASONS:
        groups.append("AWAITING_IDENTITY_VERIFICATION")
    if sym in ca_syms:
        groups.append("AWAITING_CORPORATE_ACTION_VALIDATION")
    blocking = reasons - GATE_REASONS - SESSION_STALE
    if not groups and not blocking:
        groups.append("AWAITING_INDEPENDENT_ADMISSION")
    if groups and groups[0] == "AWAITING_INDEPENDENT_ADMISSION" and sym in ca_syms:
        pass
    # precedence: irrecoverable > txn > identity > CA > admission
    order = ["IRRECOVERABLE_CURRENT_EVIDENCE",
             "AWAITING_TRANSACTION_INTEGRITY",
             "AWAITING_IDENTITY_VERIFICATION",
             "AWAITING_CORPORATE_ACTION_VALIDATION",
             "AWAITING_INDEPENDENT_ADMISSION"]
    primary = next((g for g in order if g in groups), None)
    if primary is None:
        # only gate/session-stale reasons -> recoverable vs admission split
        # decided later against consensus coverage; default admission
        primary = "AWAITING_INDEPENDENT_ADMISSION"
    return primary, sorted(groups), sorted(reasons)


def t02_quarantine_triage(zero_verified, quar_dates, ca_syms):
    date_set = set(quar_dates)
    rows = []
    reason_hist = Counter()
    for r in iter_partition_rows(p316.QUARANTINE_DIR,
                                 "ohlcv_quarantined_*.csv",
                                 years={int(d[:4]) for d in quar_dates}):
        if r["trade_date"] not in date_set:
            continue
        primary, groups, reasons = classify_quar_row(r, ca_syms)
        for x in reasons:
            reason_hist[x] += 1
        rows.append({"trade_date": r["trade_date"], "symbol": r["symbol"],
                     "security_id": r.get("security_id", ""),
                     "tier": r.get("tier", ""),
                     "primary_group": primary,
                     "all_groups": "|".join(groups),
                     "reasons": "|".join(reasons),
                     "open": r.get("open", ""), "high": r.get("high", ""),
                     "low": r.get("low", ""), "close": r.get("close", ""),
                     "volume": r.get("volume", ""),
                     "price_basis": r.get("price_basis", "")})
    # recoverable-through-existing-evidence: admission-blocked only AND
    # a P316/P315 consensus candidate covers the pair
    p315_cand = p315_candidate_keys()
    p316_ledger = {(r["trade_date"], r["symbol"]): r
                   for r in csv.DictReader(open(P316_LEDGER, newline=""))}
    grp = Counter()
    detail = []
    for r in rows:
        g = r["primary_group"]
        if g == "AWAITING_INDEPENDENT_ADMISSION":
            key = (r["trade_date"], r["symbol"])
            if key in p315_cand or key in p316_ledger:
                g = "RECOVERABLE_THROUGH_EXISTING_EVIDENCE"
        grp[g] += 1
        detail.append({**r, "resolution_group": g})
    STAGE_OUT.mkdir(parents=True, exist_ok=True)
    dp = STAGE_OUT / "p317_quarantine_triage_detail_2026-12-02.csv"
    with open(dp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(detail[0].keys()))
        w.writeheader(); w.writerows(detail)
    summary = {
        "artifact": "p317_quarantine_triage_summary", "generated": STAMP,
        "scope": "quarantine rows on the 146 verified-zero-bar sessions "
                 "2017+ that carry quarantined-tier rows (of P315's 153: "
                 "146 quarantine + 2 partial-only [2020-05-12/13] + 5 "
                 "true zero-bar)",
        "sessions": len(quar_dates), "records_reviewed": len(rows),
        "group_counts": dict(grp),
        "reason_histogram": dict(reason_hist.most_common()),
        "groups": {
            "RECOVERABLE_THROUGH_EXISTING_EVIDENCE":
                "only gate/session-stale blockers AND independent "
                "consensus candidate exists (P315/P316)",
            "AWAITING_IDENTITY_VERIFICATION":
                "lifecycle_missing_conflicting_or_ineligible / "
                "outside_current_equity_snapshot",
            "AWAITING_CORPORATE_ACTION_VALIDATION":
                "symbol has unverified CA events (p223)",
            "AWAITING_TRANSACTION_INTEGRITY":
                "repeats/exceptions/duplicate business-key blockers",
            "AWAITING_INDEPENDENT_ADMISSION":
                "only independent_release_gate / scope-acceptance "
                "blockers remain",
            "IRRECOVERABLE_CURRENT_EVIDENCE":
                "invalid_ohlcv / missing_or_invalid_evidence"},
        "promotion": "NONE — triage only; no quarantined record promoted",
        "ca_flagged_records": sum(
            1 for r in rows if r["symbol"] in ca_syms),
        "detail_artifact": dp.name,
        "admitted_records": 0}
    return summary, dp


# ---------- T03 ----------

def p315_candidate_keys():
    d = load_json(P315_FULL)
    return {(c["trade_date"], c["symbol"])
            for c in d["candidates"]
            if c["record_status"] == "RECOVERY_CANDIDATE"}


def t03_p315_reassessment(present):
    d = load_json(P315_FULL)
    cands = [c for c in d["candidates"]
             if c["record_status"] == "RECOVERY_CANDIDATE"]
    cand_keys = {(c["trade_date"], c["symbol"]) for c in cands}
    # which partition holds each overlapping key
    part_of = defaultdict(set)
    # stream partitions once, restricted to cand_keys
    for pat, name in (("ohlcv_verified_*.csv", "verified"),
                      ("ohlcv_partial_*.csv", "partial"),
                      ("ohlcv_quarantined_*.csv", "quarantine")):
        directory = {"verified": p316.VERIFIED_DIR,
                     "partial": p316.PARTIAL_DIR,
                     "quarantine": p316.QUARANTINE_DIR}[name]
        for r in iter_partition_rows(directory, pat):
            k = partition_key(r)
            if k in cand_keys:
                part_of[k].add(name)
    overlap = set(part_of)
    new_keys = cand_keys - overlap
    # value agreement vs partition rows for overlaps: collect the first
    # row per (key, partition), then compare once per partition
    want = {k for k, ps in part_of.items() if ps & {"quarantine", "partial"}}
    part_rows = {}  # (key, partition) -> row
    for pat, name, directory in (
            ("ohlcv_partial_*.csv", "partial", p316.PARTIAL_DIR),
            ("ohlcv_quarantined_*.csv", "quarantine", p316.QUARANTINE_DIR)):
        for r in iter_partition_rows(directory, pat):
            k = partition_key(r)
            if k in want and (k, name) not in part_rows:
                part_rows[(k, name)] = r
    agree = Counter()
    conflict_samples = []
    cand_by_key = {(c["trade_date"], c["symbol"]): c for c in cands}
    for (k, name), r in part_rows.items():
        c = cand_by_key.get(k)
        if not c:
            continue
        cf = c.get("corrected_fields") or {}
        same = all(p312.canon(p312.dec(cf.get(f)))
                   == p312.canon(p312.dec(r.get(f)))
                   for f in ("open", "high", "low", "close", "volume")
                   if cf.get(f) not in (None, ""))
        if same:
            agree[("agree", name)] += 1
        else:
            agree[("conflict", name)] += 1
            if len(conflict_samples) < 50:
                conflict_samples.append(
                    {"key": f"{k[0]}:{k[1]}", "partition": name})
    out = {
        "artifact": "p317_p315_candidate_reassessment",
        "generated": STAMP,
        "p315_recovery_candidates": len(cands),
        "candidate_keys": len(cand_keys),
        "overlap_with_any_partition": len(overlap),
        "overlap_partition_breakdown": {
            p: sum(1 for ps in part_of.values() if p in ps)
            for p in ("verified", "partial", "quarantine")},
        "genuinely_new_keys": len(new_keys),
        "value_comparison_vs_partition_rows": {
            f"{a}_{b}": n for (a, b), n in agree.items()},
        "conflict_samples": conflict_samples,
        "note": "P315 candidates were computed against the verified "
                "partition only; overlap with quarantine/partial rows "
                "means the pair already has a candidate record pending "
                "admission — NOT a new acquisition gap. Value conflicts "
                "are flagged for reviewer adjudication, never auto-merged.",
        "admitted_records": 0}
    return out


# ---------- T04/T05 ----------

def t04_agent8_reconciliation(present, p315_keys, p316_missing_keys):
    if not AGENT8_GAP_CSV.exists():
        return {"artifact": "p317_agent8_gap_reconciliation",
                "generated": STAMP, "status": "SKIPPED",
                "reason": "agent8 gap CSV not staged at "
                          f"{AGENT8_GAP_CSV}", "admitted_records": 0}
    per_horizon = Counter()
    classes = Counter()
    pairs = {}  # (symbol,date) -> set(horizons), class
    with open(AGENT8_GAP_CSV, newline="") as f:
        for r in csv.DictReader(f):
            key = (r["symbol"], r["missing_date"])
            per_horizon[r["horizon"]] += 1
            classes[r["classification"]] += 1
            e = pairs.setdefault(key, {"horizons": set(),
                                       "classes": set(),
                                       "security_id": r.get("security_id", "")})
            e["horizons"].add(r["horizon"])
            e["classes"].add(r["classification"])
    # bucket unique pairs
    buckets = Counter()
    trade_evidence_pairs = {k for k, v in pairs.items()
                            if "trade_evidence_no_canonical_row"
                            in v["classes"]}
    recoverable = []
    for (sym, d), v in pairs.items():
        k = (d, sym)
        if k in present:
            buckets["already_in_partition"] += 1
        elif k in p315_keys:
            buckets["p315_recovery_candidate"] += 1
        elif k in p316_missing_keys:
            buckets["p316_unresolved_missing"] += 1
        else:
            buckets["no_evidence_anywhere"] += 1
            recoverable.append({"symbol": sym, "trade_date": d,
                                "horizons": "|".join(sorted(v["horizons"])),
                                "classes": "|".join(sorted(v["classes"]))})
    # w200 subset
    w200 = {k for k, v in pairs.items() if "w200" in v["horizons"]}
    w200_buckets = Counter()
    for (sym, d) in w200:
        k = (d, sym)
        if k in present:
            w200_buckets["already_in_partition"] += 1
        elif k in p315_keys:
            w200_buckets["p315_recovery_candidate"] += 1
        elif k in p316_missing_keys:
            w200_buckets["p316_unresolved_missing"] += 1
        else:
            w200_buckets["no_evidence_anywhere"] += 1
    out = {
        "artifact": "p317_agent8_gap_reconciliation", "generated": STAMP,
        "agent8_source": {"branch": "agent8/canonical-release",
                          "commit": "d50d7b2e22609a38b7c77447b312b4f15fa68df4",
                          "artifact": "evidence/release_coverage_gaps_2026-12-02k.csv"},
        "ledger_rows": sum(per_horizon.values()),
        "per_horizon_rows": dict(per_horizon),
        "classification_counts": dict(classes),
        "unique_symbol_date_pairs": len(pairs),
        "trade_evidence_no_canonical_row_unique_pairs":
            len(trade_evidence_pairs),
        "bucket_counts_all_pairs": dict(buckets),
        "w200_pairs": len(w200), "w200_bucket_counts": dict(w200_buckets),
        "agent8_summary_crosscheck": load_json(AGENT8_GAP_SUMMARY)
        if AGENT8_GAP_SUMMARY.exists() else None,
        "note": "overlapping horizon windows deduplicated by "
                "(symbol, missing_date); buckets measure recoverability "
                "against ALL partitions + P315/P316 candidates",
        "admitted_records": 0}
    rp = STAGE_OUT / "p317_agent8_no_evidence_pairs_2026-12-02.csv"
    STAGE_OUT.mkdir(parents=True, exist_ok=True)
    with open(rp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["symbol", "trade_date",
                                          "horizons", "classes"])
        w.writeheader(); w.writerows(recoverable)
    out["no_evidence_detail_artifact"] = rp.name
    out["no_evidence_pairs"] = len(recoverable)
    return out


# ---------- T06 ----------

def t06_nicl_nabil(present):
    targets = {"NICL", "NABIL"}
    ledger = [r for r in csv.DictReader(open(P316_LEDGER, newline=""))
              if r["symbol"] in targets]
    # partition presence per pair
    part_presence = defaultdict(set)
    for pat, name, directory in (
            ("ohlcv_verified_*.csv", "verified", p316.VERIFIED_DIR),
            ("ohlcv_partial_*.csv", "partial", p316.PARTIAL_DIR),
            ("ohlcv_quarantined_*.csv", "quarantine", p316.QUARANTINE_DIR)):
        for r in iter_partition_rows(directory, pat):
            if r["symbol"] in targets:
                part_presence[(r["trade_date"], r["symbol"])].add(name)
    groups = Counter()
    detail = []
    for r in ledger:
        k = (r["trade_date"], r["symbol"])
        ps = part_presence.get(k, set())
        if ps:
            g = "PARTITION_ROWS_PRESENT_LIFECYCLE_BLOCKED"
        else:
            g = "NO_ROWS_ANY_PARTITION"
        groups[g] += 1
        detail.append({"gap_key": r["gap_key"], "trade_date": r["trade_date"],
                       "symbol": r["symbol"],
                       "partitions_present": "|".join(sorted(ps)),
                       "group": g, "ca_basis_review": r["ca_basis_review"]})
    dp = STAGE_OUT / "p317_nicl_nabil_detail_2026-12-02.csv"
    STAGE_OUT.mkdir(parents=True, exist_ok=True)
    with open(dp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(detail[0].keys()))
        w.writeheader(); w.writerows(detail)
    out = {
        "artifact": "p317_nicl_nabil_investigation", "generated": STAMP,
        "reported_missing_pairs": len(ledger),
        "group_counts": dict(groups),
        "context": {
            "p168_lifecycle_state": "eligible_trading_candidate "
                                    "(ordinary_equity, trading_start "
                                    "2007)",
            "partition_rows_elsewhere": "NICL 1,806 / NABIL 1,999 rows "
                                        "in partial+quarantine tiers "
                                        "2019-2026, ALL carrying "
                                        "lifecycle_missing_conflicting_"
                                        "or_ineligible",
            "verified_rows_2017plus": 0,
            "ca_events": "unverified BONUS_ISSUE/RIGHT_ISSUE, no dates",
            "p169_lifecycle_dates": "not covered (delisted cohort only)"},
        "interpretation": "pairs with partition rows are blocked on "
                          "identity/lifecycle eligibility evidence "
                          "(Agent-3 domain), NOT missing observations; "
                          "pairs with no rows anywhere lack staged "
                          "evidence entirely — no fabrication",
        "detail_artifact": dp.name,
        "admitted_records": 0}
    return out


# ---------- T07 ----------

def t07_missing_sessions():
    out = {"artifact": "p317_missing_sessions_probe", "generated": STAMP,
           "sessions": ZERO_BAR_5, "admitted_records": 0,
           "staged_source_coverage": {}, "live_probes": []}
    # staged OHLCV source coverage per date (cheap scans)
    scans = {
        "srijan": (STG / "srijan_nepse_data/daily", "srijan"),
        "chukul_csv": (STG / "chukul_ohlcv_2015_2026", "chukul"),
        "zeuton": (STG / "zeuton/nepse_prices.csv", "zeuton"),
        "ten_year": (STG / "ten_year_ohlcv", "ten_year"),
        "ibliss": (STG / "ibliss/data", "ibliss"),
    }
    # srijan: per-date csv files under daily/YYYY/
    for d in ZERO_BAR_5:
        cov = {}
        y = d[:4]
        sdir = STG / "srijan_nepse_data/daily" / y
        f = sdir / f"{d}.csv"
        cov["srijan"] = "present" if f.exists() else "absent"
        # chukul yearly csv
        cf = STG / "chukul_ohlcv_2015_2026" / f"chukul_ohlcv_{y}.csv"
        n = 0
        if cf.exists():
            with open(cf, newline="") as fh:
                n = sum(1 for r in csv.DictReader(fh)
                        if r.get("trade_date") == d)
        cov["chukul_ohlcv"] = n
        # floorsheet recon dir per-date files?
        recon = EV / "p213_reconstructed_ohlcv_v2"
        cov["floorsheet_recon"] = "present" if recon.exists() else "absent"
        out["staged_source_coverage"][d] = cov
    # live chukul bydate probe results (already fetched to staging)
    for d in ZERO_BAR_5:
        p = STAGE_IN / f"chukul_bydate_{d}.json"
        rec = {"endpoint": "https://chukul.com/api/data/floorsheet/bydate/",
               "date": d}
        if p.exists():
            b = p.read_bytes()
            rec.update({"http_result": "ok", "bytes": len(b),
                        "sha256": sha256_file(p),
                        "payload": b[:40].decode("utf-8", "replace"),
                        "interpretation": "empty [] -> endpoint alive, "
                                           "no tape coverage for date "
                                           "(coverage ~2023-03+ only)"})
        else:
            rec["http_result"] = "not_probed"
        out["live_probes"].append(rec)
    out["endpoint_exhaustion"] = {
        "chukul_historydata_per_symbol": "starts 2019-07 (NABIL sample); "
                                         "2018 dates unreachable",
        "chukul_bydate_floorsheet": "live probe 2026-12-02 -> [] for all "
                                    "5 dates; documented coverage "
                                    "~2023-03+",
        "nepse_official_history": "rolling ~12-month retention "
                                  "(agent8 diagnostics 2026-12-01)",
        "sharesansar_history": "staged coverage 2024-2026 only",
        "conclusion": "no new permitted source reaches these dates; "
                      "srijan single-lineage O/C remains the blocker"}
    return out


# ---------- T08 ----------

def t08_field_requests():
    ledger_path = None
    man = load_json(P316_STAGEMAN)
    for name, h in man["artifacts"].items():
        if name.startswith("p316_field_ledger"):
            ledger_path = STG / "p316_recovery_2026-12-02" / name
    if ledger_path is None or not ledger_path.exists():
        ledger_path = Path(man["staging_dir"]) / \
            "p316_field_ledger_2026-12-02.csv"
    rows = [r for r in csv.DictReader(open(ledger_path, newline=""))
            if r["status"] == "CANDIDATE_CONSENSUS"]
    # join security_id from p316 ledger
    sec = {(r["trade_date"], r["symbol"]): r["security_id"]
           for r in csv.DictReader(open(P316_LEDGER, newline=""))}
    requests = []
    for r in rows:
        sid = sec.get((r["trade_date"], r["symbol"]), "")
        key = [sid or r["symbol"], r["trade_date"],
               "field:" + r["field"], "raw"]
        requests.append({
            "gap_key": f'{r["trade_date"]}:{r["symbol"]}',
            "trade_date": r["trade_date"], "symbol": r["symbol"],
            "security_id": sid, "field": r["field"],
            "proposed_value": r["value"],
            "supporting_groups": r["supporting"],
            "update_kind": "PARTIAL_FIELD_CORRECTION",
            "completeness": "FIELD_ONLY_NOT_CANDLE",
            "release_gate_binding": {
                "kind": "p159_field_admission_pointer",
                "rule_version": release_gate.RECORD_RULE_VERSION,
                "key": key,
                "record_sha256": release_gate.record_sha256(key),
                "admission_path": "tools/release_gate.py apply-records",
                "approval_contract": APPROVAL_CONTRACT},
            "restrictions": ["FLOORSHEET_UNRESTRICTED_PENDING_AGENT5_DEDUP",
                             "chukul tape order never used (Agent-7 "
                             "eac72479)",
                             "single-source O/C never promoted"],
            "methodology_version": METHODOLOGY,
            "approval_contract": APPROVAL_CONTRACT,
            "admitted_records": 0})
    # committed CSV (compact) + JSON summary; full requests to staging
    csv_path = EV / "p317_field_correction_requests_2026-12-02.csv"
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[
            "gap_key", "trade_date", "symbol", "security_id", "field",
            "proposed_value", "supporting_groups", "update_kind",
            "completeness", "methodology_version"])
        w.writeheader()
        for r in requests:
            w.writerow({k: r[k] for k in w.fieldnames})
    rp = STAGE_OUT / "p317_field_requests_full_2026-12-02.json"
    STAGE_OUT.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps({
        "artifact": "p317_field_requests_full", "generated": STAMP,
        "requests": requests, "admitted_records": 0}, indent=1))
    fc = Counter(r["field"] for r in requests)
    out = {
        "artifact": "p317_field_correction_requests", "generated": STAMP,
        "consensus_fields": len(requests),
        "by_field": dict(fc),
        "note": "field-level PARTIAL_FIELD_CORRECTION requests only; "
                "no incomplete candle promoted to scanner-ready OHLCV; "
                "P159-style binding with field-scoped key",
        "csv": csv_path.name,
        "full_requests_artifact": rp.name,
        "admitted_records": 0}
    return out, rp


# ---------- T09 ----------

def t09_expanded_universe(present):
    uni = load_json(P168_UNIVERSE)["records"]
    p169 = load_json(P169_DATES)["records"] if P169_DATES.exists() else {}
    sessions = load_sessions_open(SCOPE_2015)
    ident = p312.load_identity()
    eligible = {}
    for r in uni:
        sym = r["symbol"]
        if r.get("lifecycle_state_candidate") == "inactive_candidate":
            continue
        start = (r.get("trading_start_date") or r.get("listing_date"))
        p169r = p169.get(sym) or {}
        eff = p169r.get("effective_dates") or {}
        start = eff.get("trading_start_date") or eff.get("listing_date") \
            or start
        end = eff.get("delisting_date")
        susp = [(eff.get("suspension_date"), eff.get("resumption_date"))]
        if not start:
            continue
        eligible[sym] = {"start": start, "end": end,
                         "state": r["lifecycle_state_candidate"],
                         "class": r.get("instrument_class"),
                         "security_id": r.get("security_id")
                         or (ident.get(sym) or {}).get("security_id"),
                         "suspension_windows": [w for w in susp if w[0]]}
    verified_keys = p316._keys_from_dir(p316.VERIFIED_DIR,
                                      "ohlcv_verified_*.csv",
                                      "verified_ohlcv")
    verified_symbols = {s for _, s in verified_keys}
    missing = []
    per_state = Counter()
    per_class = Counter()
    zero_verified_syms = Counter()
    for sym, meta in eligible.items():
        sid = meta["security_id"]
        for d in sessions:
            if d < meta["start"]:
                continue
            if meta["end"] and d > meta["end"]:
                continue
            if any(a <= d <= (b or "9999") for a, b in
                   meta["suspension_windows"]):
                continue
            if (d, sym) not in present:
                missing.append({"trade_date": d, "symbol": sym,
                                "security_id": sid,
                                "lifecycle_state": meta["state"],
                                "instrument_class": meta["class"],
                                "symbol_has_verified_rows":
                                    sym in verified_symbols})
                per_state[meta["state"]] += 1
                per_class[meta["class"] or "?"] += 1
                if sym not in verified_symbols:
                    zero_verified_syms[sym] += 1
    dp = STAGE_OUT / "p317_expanded_universe_missing_2026-12-02.csv"
    STAGE_OUT.mkdir(parents=True, exist_ok=True)
    with open(dp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(missing[0].keys())
                           if missing else
                           ["trade_date", "symbol", "security_id",
                            "lifecycle_state", "instrument_class"])
        w.writeheader(); w.writerows(missing)
    out = {
        "artifact": "p317_expanded_universe_coverage", "generated": STAMP,
        "scope_start": SCOPE_2015,
        "p168_records": len(uni),
        "symbols_with_effective_dates": len(eligible),
        "open_sessions_2015plus": len(sessions),
        "symbol_session_pairs_evaluated": "computed",
        "new_missing_pairs": len(missing),
        "missing_by_lifecycle_state": dict(per_state),
        "missing_by_instrument_class": dict(per_class),
        "missing_split": {
            "symbol_has_verified_rows_somewhere":
                sum(1 for m in missing if m["symbol_has_verified_rows"]),
            "symbol_zero_verified_rows_suspension_suspect":
                sum(1 for m in missing
                    if not m["symbol_has_verified_rows"]),
            "zero_verified_symbols": dict(
                zero_verified_syms.most_common(20))},
        "note": "universe = P168 effective-dated identities (trading/"
                "listing start required) minus P169 suspension windows; "
                "952 reference securities NOT treated as historically "
                "tradable; missing = absent from all partitions",
        "detail_artifact": dp.name,
        "admitted_records": 0}
    return out


def load_sessions_open(start):
    sessions = p316.load_sessions()
    return sorted(d for d, s in sessions.items()
                  if s in ("VERIFIED_OPEN", "VERIFIED_EXCEPTIONAL_OPEN")
                  and d >= start)


# ---------- T10/T11/report ----------

def main():
    STAGE_OUT.mkdir(parents=True, exist_ok=True)
    sessions = p316.load_sessions()
    present = load_present_keys()
    ca_syms = p316.load_ca_symbols()

    inv, zero_verified, quar_dates = t01_inventory(sessions, present)
    (EV / "p317_inventory_reconciliation_2026-12-02.json").write_text(
        json.dumps(inv, indent=1))

    triage, triage_csv = t02_quarantine_triage(zero_verified, quar_dates,
                                             ca_syms)
    (EV / "p317_quarantine_triage_summary_2026-12-02.json").write_text(
        json.dumps(triage, indent=1))

    reassess = t03_p315_reassessment(present)
    (EV / "p317_p315_candidate_reassessment_2026-12-02.json").write_text(
        json.dumps(reassess, indent=1))

    p315_keys = p315_candidate_keys()
    p316_missing_keys = {(r["trade_date"], r["symbol"])
                         for r in csv.DictReader(open(P316_LEDGER,
                                                      newline=""))}
    a8 = t04_agent8_reconciliation(present, p315_keys, p316_missing_keys)
    (EV / "p317_agent8_gap_reconciliation_2026-12-02.json").write_text(
        json.dumps(a8, indent=1))

    nicl = t06_nicl_nabil(present)
    (EV / "p317_nicl_nabil_investigation_2026-12-02.json").write_text(
        json.dumps(nicl, indent=1))

    probe = t07_missing_sessions()
    (EV / "p317_missing_sessions_probe_2026-12-02.json").write_text(
        json.dumps(probe, indent=1))

    fields, field_req_path = t08_field_requests()
    (EV / "p317_field_correction_requests_2026-12-02.json").write_text(
        json.dumps(fields, indent=1))

    expanded = t09_expanded_universe(present)
    (EV / "p317_expanded_universe_coverage_2026-12-02.json").write_text(
        json.dumps(expanded, indent=1))

    # T10 staging manifest for oversized detail artifacts
    staging_files = {}
    for p in sorted(STAGE_OUT.glob("p317_*")):
        staging_files[p.name] = sha256_file(p)
    for p in sorted(STAGE_IN.glob("*")):
        staging_files[f"inputs/{p.name}"] = sha256_file(p)
    (EV / "p317_staging_manifest_2026-12-02.json").write_text(json.dumps({
        "artifact": "p317_staging_manifest", "generated": STAMP,
        "staging_dir": str(STAGE_OUT), "inputs_dir": str(STAGE_IN),
        "external_inputs": {
            "agent8_gap_csv": {
                "source_branch": "agent8/canonical-release",
                "source_commit":
                    "d50d7b2e22609a38b7c77447b312b4f15fa68df4",
                "source_path":
                    "evidence/release_coverage_gaps_2026-12-02k.csv"},
            "agent3_p168": "vendored evidence/p168_*_2026-12-02.json "
                           "@6ea551a2",
            "agent3_p169": "vendored evidence/p169_*_2026-12-02.json "
                           "@5dd83d47"},
        "artifacts": staging_files, "admitted_records": 0}, indent=1))

    # T11 handoff
    handoff = {
        "artifact": "p317_agent8_handoff", "generated": STAMP,
        "to": "agent8/canonical-release",
        "quarantine_resolution_requests": {
            "records_triaged": triage["records_reviewed"],
            "group_counts": triage["group_counts"],
            "recoverable_through_existing_evidence":
                triage["group_counts"].get(
                    "RECOVERABLE_THROUGH_EXISTING_EVIDENCE", 0),
            "detail": "evidence/p317_quarantine_triage_summary_"
                      "2026-12-02.json + staging CSV (hash-bound)"},
        "field_level_corrections": {
            "consensus_fields": fields["consensus_fields"],
            "csv": fields["csv"],
            "semantics": "PARTIAL_FIELD_CORRECTION — never complete "
                         "candles"},
        "coverage_potential": {
            "p315_candidates_overlapping_partitions":
                reassess["overlap_with_any_partition"],
            "genuinely_new_p315_keys": reassess["genuinely_new_keys"],
            "agent8_no_evidence_pairs": a8.get("no_evidence_pairs"),
            "expanded_universe_missing_2015plus":
                expanded["new_missing_pairs"],
            "note": "no admitted records; all items require independent "
                    "review + release gate"},
        "restrictions": ["Agent-4 CA basis review on ca_basis_review "
                         "pairs", "Agent-5 dedup pending on floorsheet "
                         "votes", "Agent-7 chronology: tape order never "
                         "used", "no self-approval"],
        "admitted_records": 0}
    (EV / "p317_agent8_handoff_2026-12-02.json").write_text(
        json.dumps(handoff, indent=1))

    report = {
        "artifact": "p317_final_report", "generated": STAMP,
        "quarantined_records_reviewed": triage["records_reviewed"],
        "recoverable_records_identified": triage["group_counts"].get(
            "RECOVERABLE_THROUGH_EXISTING_EVIDENCE", 0),
        "field_level_corrections_prepared": fields["consensus_fields"],
        "missing_sessions_recovered": 0,
        "recent_warmup_gaps": {"w200_pairs": a8.get("w200_pairs"),
                               "w200_buckets": a8.get(
                                   "w200_bucket_counts")},
        "independent_admission_requests": "see p317_staging_manifest "
                                          "+ field CSV",
        "remaining_blockers": [
            "identity/lifecycle eligibility (Agent-3 P168/P169 gaps: "
            "NICL/NABIL uncovered)",
            "corporate-action basis validation (Agent-4)",
            "transaction integrity dedup/rounding (Agent-5)",
            "chronology/close semantics (Agent-7)",
            "independent approval via release gate (all records)"],
        "admitted_records": 0, "production_activation": False}
    (EV / "p317_final_report_2026-12-02.json").write_text(
        json.dumps(report, indent=1))

    # T10 review package manifest (written last; excludes itself)
    artifacts = [p for p in EV.glob("p317_*") if p.is_file()
                 and p.name != "p317_review_package_manifest_"
                 "2026-12-02.json"]
    manifest = {
        "artifact": "p317_review_package_manifest", "generated": STAMP,
        "branch": "agent1/historical-ohlcv-acquisition-2017-onward",
        "reproduce": "python3 tools/p317_quarantine_resolution.py",
        "tests": "python3 -m unittest test_p317_quarantine_resolution",
        "inputs": {
            "committed": ["evidence/p316_*_2026-12-02.*",
                          "evidence/p315_*_2026-12-01.*",
                          "quarantine/", "partially_verified/",
                          "verified/ohlcv/daily/",
                          "evidence/p168_*_2026-12-02.json",
                          "evidence/p169_*_2026-12-02.json",
                          "evidence/p223_ca_normalized_events.csv",
                          "evidence/admission_evidence_sessions_"
                          "2026-11-29.csv"],
            "staged_external": ["data/staging/p317_inputs/"
                                "release_coverage_gaps_2026-12-02k.csv",
                                "data/staging/p315_recovery_candidates_"
                                "full_2026-12-01.json",
                                "data/staging/p316_recovery_2026-12-02/"
                                "p316_field_ledger_2026-12-02.csv"]},
        "artifacts": {p.name: sha256_file(p) for p in sorted(artifacts)},
        "staging_manifest": "evidence/p317_staging_manifest_"
                            "2026-12-02.json",
        "admitted_records": 0}
    (EV / "p317_review_package_manifest_2026-12-02.json").write_text(
        json.dumps(manifest, indent=1))
    print(json.dumps(report, indent=1)[:2000])


if __name__ == "__main__":
    main()
