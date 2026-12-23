#!/usr/bin/env python3
"""P151 dynamic evidence readiness for the 77 unverified lifecycle cases.

Computes per-symbol evidence readiness AT RUN TIME from current state —
never a frozen snapshot:

  - P146 primary-evidence matrix (required artifacts, cohort, status)
  - live capture archive scan (P149 fail-closed index integrity)
  - latest P150 public-source probe results (per-source availability)

Readiness states (fail-closed):

  OFFICIAL_EVIDENCE_PRESENT_REVIEW   official-authority capture(s) matched
  NON_OFFICIAL_EVIDENCE_ONLY         only secondary/synthetic captures matched
  NO_EVIDENCE_CAPTURED               nothing matched; acquisition_blocked
                                     reflects live source availability
  READINESS_UNKNOWN_ARCHIVE_ERRORS   archive scan found integrity errors —
                                     no readiness claim is possible

Source availability is derived ONLY from recorded probe evidence; when no
probe report exists every source is UNKNOWN (never assumed reachable).

Emits evidence/p151_dynamic_readiness_<stamp>.{json,csv}.
admitted_records=0 — review-only, no promotion, no self-approval.

Usage:
  python3 tools/p151_dynamic_evidence_readiness.py run
  python3 tools/p151_dynamic_evidence_readiness.py run --captures-root DIR
"""
import argparse
import csv
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
MATRIX_JSON = EVID / "p146_primary_evidence_matrix_2026-12-01.json"
PROBE_JSON = EVID / "p150_public_source_capture_results_2026-12-01.json"
DEFAULT_CAPTURES_ROOT = EVID / "captures"
STAMP = "2026-12-01"
OUT_JSON = EVID / f"p151_dynamic_readiness_{STAMP}.json"
OUT_CSV = EVID / f"p151_dynamic_readiness_{STAMP}.csv"


def _load_intake():
    spec = importlib.util.spec_from_file_location(
        "p147_intake", ROOT / "tools" / "p147_capture_intake.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _norm_sid(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value) if 1 <= value <= 9999999999 else None
    if isinstance(value, str) and value.isdigit() and len(value) <= 10:
        n = int(value)
        return str(n) if n >= 1 else None
    return None


def source_availability(probe_report: dict | None) -> dict:
    """Map each probed source to its latest recorded availability.

    Fail-closed: missing/malformed probe evidence -> empty map (callers
    treat absent sources as UNKNOWN, never reachable).
    """
    out = {}
    if not isinstance(probe_report, dict):
        return out
    probes = probe_report.get("probes")
    if not isinstance(probes, list):
        return out
    for p in probes:
        if not isinstance(p, dict):
            continue
        src = p.get("source")
        if not isinstance(src, str) or not src.strip():
            continue
        reachable = p.get("http_status") == 200
        out[src.strip()] = {
            "reachable": reachable,
            "failure_category": p.get("failure_category"),
            "credentials_required": bool(p.get("credentials_required")),
            "acquirable_without_credentials":
                p.get("acquirable_without_credentials"),
            "retrieved_at": p.get("retrieved_at"),
            "probe_artifact": probe_report.get("artifact"),
        }
    return out


def _any_source_reachable(avail: dict) -> bool:
    return any(v.get("reachable") for v in avail.values())


def match_captures(symbol_rec: dict, import_records: list[dict]) -> list[dict]:
    """Match import records to a matrix symbol by symbol/ISIN/security-id."""
    sym = symbol_rec["symbol"]
    isin = symbol_rec.get("isin")
    sid = _norm_sid(symbol_rec.get("security_id"))
    matched = []
    for rec in import_records:
        if rec.get("symbol") == sym or \
                (isin and rec.get("isin") == isin) or \
                (sid and _norm_sid(rec.get("security_id")) == sid):
            matched.append(rec)
    return matched


def compute_readiness(matrix: dict, import_records: list[dict],
                      archive_errors: list[str],
                      probe_report: dict | None) -> dict:
    """Pure readiness computation. Returns the full report dict."""
    avail = source_availability(probe_report)
    symbols = matrix.get("symbols")
    if not isinstance(symbols, list):
        raise ValueError("matrix.symbols missing or not a list")

    archive_degraded = bool(archive_errors)
    any_reachable = _any_source_reachable(avail)
    probe_present = isinstance(probe_report, dict) and bool(
        probe_report.get("probes"))

    rows = []
    for sym in symbols:
        if not isinstance(sym, dict) or not sym.get("symbol"):
            raise ValueError("matrix symbol record malformed")
        matched = match_captures(sym, import_records)
        official = [r for r in matched
                    if r.get("source_authority") == "official"]
        non_official = [r for r in matched
                        if r.get("source_authority") != "official"]
        acquisition = None

        if archive_degraded:
            state = "READINESS_UNKNOWN_ARCHIVE_ERRORS"
        elif official:
            state = "OFFICIAL_EVIDENCE_PRESENT_REVIEW"
        elif matched:
            state = "NON_OFFICIAL_EVIDENCE_ONLY"
        elif not probe_present:
            state = "NO_EVIDENCE_CAPTURED"
            acquisition = "ACQUISITION_STATUS_UNKNOWN_NO_PROBE"
        elif any_reachable:
            state = "NO_EVIDENCE_CAPTURED"
            acquisition = "AWAITING_CAPTURE"
        else:
            state = "NO_EVIDENCE_CAPTURED"
            acquisition = "ACQUISITION_BLOCKED_ALL_SOURCES_UNREACHABLE"

        rows.append({
            "symbol": sym["symbol"],
            "cohort": sym.get("cohort"),
            "p146_status": sym.get("status"),
            "tier": sym.get("tier"),
            "security_id": sym.get("security_id"),
            "isin": sym.get("isin"),
            "required_primary_evidence":
                sym.get("required_primary_evidence") or [],
            "identity_boundary_case": bool(sym.get("identity_boundary_case")),
            "sparse_or_relisted_review":
                bool(sym.get("sparse_or_relisted_review")),
            "readiness_state": state,
            "acquisition_state": acquisition,
            "official_capture_ids":
                [r.get("capture_id") for r in official],
            "non_official_capture_ids":
                [r.get("capture_id") for r in non_official],
            "admitted_records": 0,
        })

    order = {"scanner_unverified_62": 0, "masterdata_only_15": 1}
    rank = {
        "READINESS_UNKNOWN_ARCHIVE_ERRORS": -1,
        "OFFICIAL_EVIDENCE_PRESENT_REVIEW": 0,
        "NON_OFFICIAL_EVIDENCE_ONLY": 1,
        "NO_EVIDENCE_CAPTURED": 2,
    }
    acq_rank = {"AWAITING_CAPTURE": 0,
                "ACQUISITION_BLOCKED_ALL_SOURCES_UNREACHABLE": 1,
                "ACQUISITION_STATUS_UNKNOWN_NO_PROBE": 2}
    rows.sort(key=lambda r: (
        order.get(r["cohort"], 9), rank[r["readiness_state"]],
        acq_rank.get(r["acquisition_state"] or "", 9), r["symbol"]))

    counts = {}
    for r in rows:
        counts[r["readiness_state"]] = counts.get(r["readiness_state"], 0) + 1

    return {
        "admitted_records": 0,
        "artifact": "p151_dynamic_evidence_readiness",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "basis": {
            "matrix": "evidence/p146_primary_evidence_matrix_2026-12-01.json",
            "probe_report": ("evidence/p150_public_source_capture_results"
                             "_2026-12-01.json" if probe_present else None),
            "import_scan": "live p147 capture archive scan",
        },
        "total_symbols": len(rows),
        "state_counts": counts,
        "archive": {
            "captures_scanned": len(import_records),
            "integrity_errors": archive_errors,
            "state": "DEGRADED" if archive_degraded else "CLEAN",
        },
        "source_availability": avail,
        "probe_evidence_present": probe_present,
        "any_source_reachable": any_reachable,
        "symbols": rows,
    }


def cmd_run(args) -> int:
    intake = _load_intake()
    matrix = json.loads(MATRIX_JSON.read_text())
    captures_root = Path(args.captures_root) if args.captures_root \
        else DEFAULT_CAPTURES_ROOT
    import_records, rec_errors = intake._iter_import_records(captures_root)
    _ids, scan_errors = intake.scan_capture_archive(captures_root)
    archive_errors = sorted(set(rec_errors + scan_errors))
    probe_report = None
    if PROBE_JSON.is_file():
        try:
            probe_report = json.loads(PROBE_JSON.read_text())
        except Exception as e:
            archive_errors = archive_errors + [
                f"probe report unreadable: {PROBE_JSON.name}: {e}"]
            probe_report = {"probes": []}
    report = compute_readiness(matrix, import_records, archive_errors,
                               probe_report)

    out_json = Path(args.out) if args.out else OUT_JSON
    out_json.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    out_csv = out_json.with_suffix(".csv")
    fields = ["symbol", "cohort", "p146_status", "tier", "readiness_state",
              "acquisition_state", "official_capture_ids",
              "non_official_capture_ids", "required_primary_evidence",
              "identity_boundary_case", "sparse_or_relisted_review",
              "admitted_records"]
    with out_csv.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in report["symbols"]:
            w.writerow({
                **{k: r[k] for k in fields if k in r},
                "official_capture_ids": "|".join(r["official_capture_ids"]),
                "non_official_capture_ids":
                    "|".join(r["non_official_capture_ids"]),
                "required_primary_evidence":
                    " | ".join(r["required_primary_evidence"]),
            })
    print(f"wrote {_rel(out_json)} and {_rel(out_csv)} "
          f"({report['total_symbols']} symbols, "
          f"archive={report['archive']['state']}, "
          f"states={report['state_counts']})")
    return 0


def _rel(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(ROOT.resolve()))
    except ValueError:
        return str(p)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("run")
    pr.add_argument("--captures-root", default=None)
    pr.add_argument("--out", default=None)
    pr.set_defaults(fn=cmd_run)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
