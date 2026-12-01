#!/usr/bin/env python3
"""P160 — independent read-only audit & replay for P159 record-level
admission.

Reconciles every RELEASED record in a release_record_admission report
against its exact source evidence, request, rule version, approval
artifact and hash-chained decision log — recomputing every dependency
rather than trusting reported states. Read-only: never writes to
release_gate artifacts; the only output is an audit report on stdout
(or --out).

Verdicts per record:
  VERIFIED      reported state reproduces exactly from artifacts
  INCONSISTENT  artifacts exist but recompute to a different state/hash
  INCOMPLETE    required artifact missing (approval, request, tiers...)
  UNVERIFIABLE  cannot recompute (e.g. evidence object not derivable)

Global integrity failures (bad request hash, corrupt tiers, broken
shared config) are reported separately from record-level failures.

Usage:
  python3 tools/p160_record_admission_audit.py audit  --root R [--report P]
  python3 tools/p160_record_admission_audit.py replay --root R [--stamp S]
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load(name, filename):
    p = Path(__file__).resolve().parent / filename
    spec = importlib.util.spec_from_file_location(name, p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


_rg = _load("release_gate_mod", "release_gate.py")
_p156 = _load("p156_mod", "p156_admission_verification.py")

AUDIT_VERSION = "p160.v1"


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("utf-8")


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _find_report(root: Path, explicit: str | None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.is_file() else None
    reps = sorted((root / "evidence").glob("release_record_admission_*.json"))
    return reps[-1] if reps else None


def _load_request(root: Path, report: dict):
    name = report.get("request")
    if not name:
        return None, "report_missing_request_ref"
    p = root / "evidence" / name
    if not p.is_file():
        return None, f"request_missing:{name}"
    try:
        return json.loads(p.read_text()), None
    except Exception as e:
        return None, f"request_unreadable:{e}"


def _reconstruct_records(root: Path, request: dict):
    """Re-derive tier-A records + evidence objects from bound artifacts.
    Returns (records_by_key, global_errors)."""
    tiers_name = request.get("tier_report")
    tiers_path = root / "evidence" / tiers_name if tiers_name else None
    if tiers_path is None or not tiers_path.is_file():
        return {}, [f"tier_report_missing:{tiers_name}"]
    try:
        if _sha256_file(tiers_path) != request.get("tier_report_sha256"):
            return {}, ["tier_report_hash_mismatch"]
    except OSError as e:
        return {}, [f"tier_report_unreadable:{e}"]
    try:
        tiers = json.loads(tiers_path.read_text())
    except Exception as e:
        return {}, [f"tier_report_unparseable:{e}"]
    report = _rg._report(tiers)
    records, errors = _rg._tier_a_records(root, request, report)
    if errors:
        return {}, [f"records_derivation_failed:{e}" for e in errors]
    by_key = {}
    for r in records:
        by_key[json.dumps(r["key"], sort_keys=True)] = r
    return by_key, []


def _check_decision_log(root: Path, stamp: str, expected_states: dict):
    """Verify hash chain + coverage of the per-record decision log."""
    problems = []
    log = root / "evidence" / f"release_record_decisions_{stamp}.jsonl"
    if not log.is_file():
        return [f"decision_log_missing:{log.name}"], {}
    seen_hashes = set()
    states = {}
    prev = None
    for i, line in enumerate(log.read_text().splitlines()):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except Exception:
            problems.append(f"decision_log_line_{i}_unparseable")
            continue
        rh = rec.get("record_hash")
        body = {k: v for k, v in rec.items() if k != "record_hash"}
        if _p156._record_hash(body) != rh:
            problems.append(f"decision_log_line_{i}_hash_mismatch")
        if rh in seen_hashes:
            problems.append(f"decision_log_duplicate_entry:{rh[:12]}")
        seen_hashes.add(rh)
        if prev is not None and rec.get("prev_record_hash") != prev:
            problems.append(f"decision_log_chain_break_at_line_{i}")
        prev = rh
        key = json.dumps(rec.get("key"), sort_keys=True)
        states[key] = rec.get("state")
    # coverage: every released record should appear in the log
    for k, st in expected_states.items():
        if st == "RELEASED" and k not in states:
            problems.append(f"released_record_missing_from_log:{k[:40]}")
    return problems, states


def audit(root: Path, report_path: str | None = None,
          check_log: bool = True) -> dict:
    root = Path(root)
    out = {
        "audit_version": AUDIT_VERSION,
        "audited_at": datetime.now(timezone.utc).isoformat(),
        "root": str(root),
        "report": None,
        "global": {"status": "OK", "problems": []},
        "records": [],
        "summary": {},
        "admitted_records": 0,
    }
    rep_path = _find_report(root, report_path)
    if rep_path is None:
        out["global"]["status"] = "UNVERIFIABLE"
        out["global"]["problems"].append("no release_record_admission report")
        return out
    out["report"] = str(rep_path)
    try:
        rep = json.loads(rep_path.read_text())
    except Exception as e:
        out["global"]["status"] = "UNVERIFIABLE"
        out["global"]["problems"].append(f"report_unreadable:{e}")
        return out
    if rep.get("kind") != "release_record_admission":
        out["global"]["problems"].append("report_kind_mismatch")
    request, rerr = _load_request(root, rep)
    if rerr:
        out["global"]["status"] = "INCOMPLETE"
        out["global"]["problems"].append(rerr)
        records_by_key, gerrs = {}, []
    else:
        records_by_key, gerrs = _reconstruct_records(root, request)
    out["global"]["problems"].extend(gerrs)
    if gerrs:
        out["global"]["status"] = "INCOMPLETE"

    decisions = rep.get("records") or []
    # duplicate detection inside the report itself
    seen_keys = {}
    for d in decisions:
        k = json.dumps(d.get("key"), sort_keys=True)
        seen_keys[k] = seen_keys.get(k, 0) + 1
    dup_report_keys = {k for k, c in seen_keys.items() if c > 1}

    # approval artifacts inventory
    appr_dir = root / "evidence" / "record_approvals"
    appr_files = {p.stem: p for p in appr_dir.glob("*.json")} \
        if appr_dir.is_dir() else {}
    referenced = set()

    log_states = {}
    if check_log:
        stamp = rep_path.stem.replace("release_record_admission_", "")
        log_problems, log_states = _check_decision_log(
            root, stamp, {json.dumps(d.get("key"), sort_keys=True):
                          d.get("state") for d in decisions})
        out["global"]["problems"].extend(log_problems)
        if log_problems:
            out["global"]["status"] = "INCONSISTENT" \
                if out["global"]["status"] == "OK" else out["global"]["status"]
        log_states = log_states

    for d in decisions:
        rec = {
            "key": d.get("key"),
            "record_sha256": d.get("record_sha256"),
            "reported_state": d.get("state"),
            "verdict": None,
            "reasons": [],
        }
        kjson = json.dumps(d.get("key"), sort_keys=True)
        # 1. record hash reproduces
        try:
            if _rg.record_sha256(d.get("key")) != d.get("record_sha256"):
                rec["reasons"].append("record_sha256_mismatch")
        except Exception as e:
            rec["reasons"].append(f"record_sha256_uncomputable:{e}")
        # 2. duplicate inside report
        if kjson in dup_report_keys:
            rec["reasons"].append("duplicate_record_in_report")
        # 3. reconstruct evidence hash from bound artifacts
        src = records_by_key.get(kjson)
        if src is None and request is not None:
            rec["verdict"] = "UNVERIFIABLE"
            rec["reasons"].append("record_not_derivable_from_bound_evidence")
        elif src is not None and request is not None:
            esha = _rg.record_evidence_sha256(
                src, request, request.get("tier_report_sha256"))
            if esha != d.get("evidence_sha256"):
                rec["reasons"].append("evidence_sha256_mismatch")
            # 4. approval artifact
            rsha = d.get("record_sha256")
            appr_path = appr_files.get(rsha)
            if appr_path is None:
                rec["reasons"].append("approval_artifact_missing")
            else:
                referenced.add(rsha)
                perr, _ = _rg.verify_record_approval(
                    root, rsha, esha, request)
                if perr:
                    rec["reasons"].extend(f"approval:{e}" for e in perr)
            # 5. decision-log agreement
            if check_log and kjson in log_states and \
                    log_states[kjson] != d.get("state"):
                rec["reasons"].append(
                    f"decision_log_state_mismatch:"
                    f"{log_states[kjson]}")
        # verdict rollup
        if rec["verdict"] is None:
            rec["verdict"] = "VERIFIED" if not rec["reasons"] \
                else ("INCOMPLETE" if any(
                    "missing" in r or "not_derivable" in r
                    for r in rec["reasons"]) else "INCONSISTENT")
        # downgrade: reported RELEASED must be fully clean
        if d.get("state") == "RELEASED" and rec["verdict"] != "VERIFIED":
            rec["verdict"] = "INCONSISTENT" if rec["verdict"] == "VERIFIED" \
                else rec["verdict"]
        out["records"].append(rec)

    # orphaned / unexpected approvals
    for stem, p in appr_files.items():
        if stem not in referenced:
            try:
                doc = json.loads(p.read_text())
                kind_ok = doc.get("kind") == _rg.RECORD_APPROVAL_KIND
            except Exception:
                kind_ok = False
            out["global"]["problems"].append(
                f"orphaned_approval_artifact:{stem[:16]}"
                + ("" if kind_ok else ":unexpected_kind"))
    # summary
    verdicts = {}
    for r in out["records"]:
        verdicts[r["verdict"]] = verdicts.get(r["verdict"], 0) + 1
    released = sum(1 for d in decisions if d.get("state") == "RELEASED")
    verified_released = sum(
        1 for r, d in zip(out["records"], decisions)
        if d.get("state") == "RELEASED" and r["verdict"] == "VERIFIED")
    out["summary"] = {
        "records_in_report": len(decisions),
        "released_reported": released,
        "released_verified": verified_released,
        "verdicts": verdicts,
        "duplicate_keys_in_report": len(dup_report_keys),
        "approval_artifacts": len(appr_files),
        "approval_artifacts_referenced": len(referenced),
    }
    out["admitted_records"] = verified_released \
        if verified_released == released else 0
    return out


def replay(root: Path, stamp: str | None = None) -> dict:
    """Deterministic reconstruction: recompute every record decision from
    preserved artifacts and diff against the committed report."""
    root = Path(root)
    rep_path = _find_report(root, None)
    if rep_path is None:
        return {"replay_version": AUDIT_VERSION, "status": "UNVERIFIABLE",
                "problems": ["no release report"], "admitted_records": 0}
    rep = json.loads(rep_path.read_text())
    request, rerr = _load_request(root, rep)
    if rerr:
        return {"replay_version": AUDIT_VERSION, "status": "INCOMPLETE",
                "problems": [rerr], "admitted_records": 0}
    records_by_key, gerrs = _reconstruct_records(root, request)
    if gerrs:
        return {"replay_version": AUDIT_VERSION,
                "status": "INCOMPLETE", "problems": gerrs,
                "admitted_records": 0}
    diffs = []
    reconstructed = []
    for kjson, src in sorted(records_by_key.items()):
        rsha = _rg.record_sha256(src["key"])
        esha = _rg.record_evidence_sha256(
            src, request, request.get("tier_report_sha256"))
        perr, _ = _rg.verify_record_approval(
            root, rsha, esha, request)
        expected = "RELEASED" if not perr else "BLOCKED_APPROVAL"
        reconstructed.append({
            "key": src["key"], "record_sha256": rsha,
            "evidence_sha256": esha, "reconstructed_state": expected,
            "approval_errors": perr})
    reported = {json.dumps(d.get("key"), sort_keys=True): d
                for d in rep.get("records") or []}
    for r in reconstructed:
        kjson = json.dumps(r["key"], sort_keys=True)
        d = reported.get(kjson)
        if d is None:
            diffs.append({"key": r["key"],
                          "issue": "missing_from_report",
                          "reconstructed": r["reconstructed_state"]})
        elif d.get("state") != r["reconstructed_state"]:
            diffs.append({"key": r["key"],
                          "issue": "state_mismatch",
                          "reported": d.get("state"),
                          "reconstructed": r["reconstructed_state"]})
        elif d.get("record_sha256") != r["record_sha256"] or \
                d.get("evidence_sha256") != r["evidence_sha256"]:
            diffs.append({"key": r["key"], "issue": "hash_mismatch"})
    for kjson, d in reported.items():
        if kjson not in {json.dumps(r["key"], sort_keys=True)
                         for r in reconstructed}:
            diffs.append({"key": d.get("key"),
                          "issue": "reported_record_not_in_evidence"})
    return {
        "replay_version": AUDIT_VERSION,
        "status": "RECONCILED" if not diffs else "DIVERGENT",
        "report": str(rep_path),
        "records_reconstructed": len(reconstructed),
        "diffs": diffs,
        "admitted_records": sum(
            1 for r in reconstructed
            if r["reconstructed_state"] == "RELEASED")
        if not diffs else 0,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("audit", "replay"):
        sp = sub.add_parser(name)
        sp.add_argument("--root", required=True)
        if name == "audit":
            sp.add_argument("--report", default=None)
            sp.add_argument("--no-log", action="store_true")
        else:
            sp.add_argument("--stamp", default=None)
        sp.add_argument("--out", default=None)
        sp.set_defaults(fn=audit if name == "audit" else replay)
    args = ap.parse_args()
    if args.cmd == "audit":
        result = audit(Path(args.root), args.report,
                       check_log=not args.no_log)
    else:
        result = replay(Path(args.root), args.stamp)
    text = json.dumps(result, indent=1, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(text)
    print(text, end="")
    ok = result.get("global", {}).get("status") in (None, "OK") \
        if args.cmd == "audit" else result.get("status") == "RECONCILED"
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
