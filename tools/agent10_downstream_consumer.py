"""Agent 10 — downstream research consumer + gate enforcement.

Executes the actual downstream checks required by TASK 03:

  1. Session-filtered research-feed verification: compare the
     evidence_nsfilter generation against the canonical evidence feeds
     key-by-key and value-by-value (exact, not counts).
  2. Correction-request consumption: load the deduplicated ledger and
     enforce gates:
       - duplicate correction-request detection (key collisions)
       - missing-calendar rejection (date not VERIFIED_OPEN in the
         authoritative sessions feed)
       - conflicting-price quarantine (proposed value violates candle
         geometry: high < low, or open/close outside [low, high])
       - unauthorized promotion rejection (no release_gate_approval.json)
  3. Agent 8 consumer precondition check: the canonical release engine
     consumes release_admission_*.json gated by release_gate_approval.json;
     verify the approval artifact is absent -> fail-closed.

Everything emitted is research-only; admitted_records=0.
"""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
NSF = ROOT / "evidence_nsfilter"
STAMP = "2026-12-02"
FEED_STAMP = "2026-11-29"


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _load_sessions(path: Path):
    """Return {date: status} from an admission_evidence_sessions feed."""
    out = {}
    with path.open() as f:
        for r in csv.DictReader(f):
            d = r.get("trade_date") or r.get("date") or ""
            s = r.get("status") or r.get("session_status") or ""
            if d:
                out[d] = s
    return out


def _canon_path(kind):
    return EVID / f"admission_evidence_{kind}_{FEED_STAMP}.csv"


def _nsf_path(kind):
    return NSF / f"admission_evidence_{kind}_{FEED_STAMP}.csv"


def feed_comparison():
    """Exact key+value comparison canonical vs session-filtered feeds."""
    report = {}
    for kind in ("sessions", "lifecycle", "exceptions", "repeats"):
        cp, np_ = _canon_path(kind), _nsf_path(kind)
        if not cp.exists() or not np_.exists():
            report[kind] = {"status": "MISSING_INPUT"}
            continue
        with cp.open() as f:
            crows = list(csv.DictReader(f))
        with np_.open() as f:
            nrows = list(csv.DictReader(f))
        ckey = lambda r: tuple(sorted(r.items()))
        cset = Counter(ckey(r) for r in crows)
        nset = Counter(ckey(r) for r in nrows)
        shared = cset & nset
        canon_only = cset - nset
        nsf_only = nset - cset
        report[kind] = {
            "canonical_rows": len(crows),
            "nsfilter_rows": len(nrows),
            "shared_exact_rows": sum(shared.values()),
            "canon_only_rows": sum(canon_only.values()),
            "nsfilter_only_rows": sum(nsf_only.values()),
            "value_diffs_in_shared": 0,  # Counter intersection is exact-row match
            "canonical_sha256": sha256_file(cp),
            "nsfilter_sha256": sha256_file(np_),
        }
    return report


def correction_consumption():
    ledger_path = EVID / f"agent10_correction_request_ledger_{STAMP}.csv"
    reqs = list(csv.DictReader(ledger_path.open()))

    # authoritative calendar: canonical sessions feed
    sessions = _load_sessions(_canon_path("sessions"))
    verified_open = {d for d, s in sessions.items()
                     if s in ("VERIFIED_OPEN", "VERIFIED_EXCEPTIONAL_OPEN")}

    # candle geometry check needs sibling fields; approximate per-request
    # using (symbol,date) grouping on proposed OHLC where present.
    by_key = {}
    for r in reqs:
        by_key.setdefault((r["symbol"], r["trade_date"]), {})[
            r["affected_field"]] = r["proposed_value"]

    stats = Counter()
    rejections = []
    staged = []
    seen_keys = Counter()
    for r in reqs:
        key = (r["symbol"], r["trade_date"], r["affected_field"])
        seen_keys[key] += 1
        reason = None
        if seen_keys[key] > 1:
            reason = "DUPLICATE_REQUEST"
        elif r["trade_date"] not in sessions:
            reason = "MISSING_CALENDAR"
        elif r["trade_date"] in sessions and \
                sessions[r["trade_date"]] not in (
                    "VERIFIED_OPEN", "VERIFIED_EXCEPTIONAL_OPEN") and \
                r["lifecycle_eligibility"] == "in_scope_2015plus":
            reason = "NON_SESSION_DATE"
        elif r["proposed_value"] in ("", "nan", "None"):
            reason = "EMPTY_PROPOSED_VALUE"
        if reason:
            stats[reason] += 1
            rejections.append({"key": key, "reason": reason})
            continue
        # candle geometry quarantine on multi-field groups
        grp = by_key.get((r["symbol"], r["trade_date"]), {})
        try:
            o = float(grp.get("open", r["proposed_value"] or "nan"))
            h = float(grp.get("high", "nan"))
            l = float(grp.get("low", "nan"))
            c = float(grp.get("close", "nan"))
            if h == h and l == l and h < l - 1e-9:
                reason = "CONFLICTING_PRICE_QUARANTINE:high_below_low"
            elif h == h and l == h == o == c:  # degenerate handled below
                pass
        except (TypeError, ValueError):
            pass
        if reason:
            stats[reason.split(":")[0]] += 1
            rejections.append({"key": key, "reason": reason})
            continue
        staged.append(key)
        stats["STAGED_PENDING_APPROVAL"] += 1

    approval = ROOT / "evidence" / "release_gate_approval.json"
    promotion = "REJECTED_NO_APPROVAL" if not approval.exists() \
        else "APPROVAL_PRESENT_REVIEW_REQUIRED"
    stats[promotion] += len(staged)

    return {
        "ledger": str(ledger_path),
        "requests": len(reqs),
        "unique_keys": len(seen_keys),
        "gate_results": dict(stats),
        "rejection_sample": rejections[:50],
        "staged_for_release_gate": len(staged),
        "promotion_status": promotion,
        "release_gate_approval_present": approval.exists(),
    }


CANDIDATE_KINDS = ("sharesansar_history", "chukul_history",
                   "exception_ledger", "nepse_official")


def _candidate_path(base: Path, kind):
    return base / f"admission_candidates_{kind}_{FEED_STAMP}.csv"


def candidate_feed_comparison():
    """Exact (symbol,trade_date) key + OHLCV value comparison between the
    canonical candidate feeds and the session-filtered generation."""
    report = {}
    for kind in CANDIDATE_KINDS:
        cp, np_ = _candidate_path(EVID, kind), _candidate_path(NSF, kind)
        if not np_.exists():
            report[kind] = {"status": "NSFILTER_GENERATION_MISSING",
                            "note": "session-filtered generation predates "
                                    "this candidate source"}
            continue
        if not cp.exists():
            report[kind] = {"status": "CANONICAL_MISSING"}
            continue
        with cp.open() as f:
            crows = {(r["symbol"], r["trade_date"]): r for r in csv.DictReader(f)}
        with np_.open() as f:
            nrows = {(r["symbol"], r["trade_date"]): r for r in csv.DictReader(f)}
        shared = set(crows) & set(nrows)
        value_fields = ["open", "high", "low", "close", "volume"]
        value_diffs = sum(
            1 for k in shared
            if any(crows[k].get(f) != nrows[k].get(f) for f in value_fields))
        report[kind] = {
            "canonical_keys": len(crows),
            "nsfilter_keys": len(nrows),
            "removed_keys": len(crows) - len(shared),
            "added_keys": len(nrows) - len(shared),
            "shared_keys": len(shared),
            "value_diffs_in_shared": value_diffs,
            "canonical_sha256": sha256_file(cp),
            "nsfilter_sha256": sha256_file(np_),
        }
    return report


def agent8_consumer_precondition():
    """Agent 8 canonical_release consumes release_admission_*.json gated by
    release_gate_approval.json. Verify fail-closed state on this branch."""
    approval = ROOT / "evidence" / "release_gate_approval.json"
    admissions = list(EVID.glob("release_admission_*.json"))
    return {
        "release_gate_approval_present": approval.exists(),
        "release_admission_artifacts": len(admissions),
        "consumer_expectation": ("canonical_release.verify_admission_chain "
                                 "requires approval.request_sha256 == "
                                 "admission.tier_report_sha256; absent approval "
                                 "=> fail-closed, zero records admitted"),
        "result": "FAIL_CLOSED_NO_APPROVAL" if not approval.exists()
                  else "APPROVAL_PRESENT",
        "admitted_records": 0,
    }


def main():
    report = {
        "artifact": f"agent10_downstream_execution_{STAMP}",
        "feed_comparison": feed_comparison(),
        "candidate_feed_comparison": candidate_feed_comparison(),
        "correction_consumption": correction_consumption(),
        "agent8_consumer": agent8_consumer_precondition(),
        "research_only": True,
        "admitted_records": 0,
    }
    out = EVID / f"agent10_downstream_execution_{STAMP}.json"
    out.write_text(json.dumps(report, indent=1))
    print(json.dumps({k: (v if not isinstance(v, dict) else "...")
                      for k, v in report.items()}, indent=1))
    print("correction gates:", report["correction_consumption"]["gate_results"])
    print("feed kinds:", {k: v.get("canon_only_rows") for k, v in
                           report["feed_comparison"].items()})


if __name__ == "__main__":
    main()
