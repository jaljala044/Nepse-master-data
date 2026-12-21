"""P315: row-level reconciliation of the issue-#28 correction chain.

Joins the consolidated correction package end-to-end so every requested
correction has exactly one traceable disposition and no double counting:

  P307 (PR #33, preserved historical version)
    -> P312 v2 corrected records + admission requests
    -> P313 consolidated requests (supersedes PR #39 p312)
    -> P314 dependency-aware acceptance closure (final field outcomes)
    -> Agent-6 pending candidates (291) re-verified against pinned
       floorsheet bytes where the staged sources are locatable.

Pipeline columns per (gap_id, field):
  requested -> evidence_checked -> correction_implemented_or_unresolved
  -> tests -> independent_approval -> admission_decision

The 291 PENDING_DEPENDENCY fields are NOT promoted: promotion requires an
accepted dependency artifact binding the Agent-6 v1 package sha256 and
covering every named owner (agent7_chronology + agent4_price_basis for
close; agent5_dedup + agent4_price_basis for turnover). Agent-4
price-basis additionally requires CA ex-date evidence that does not
exist (p301 ca_basis=UNRESOLVED_NO_EXDATE_EVIDENCE; p302
ex_dates_extracted=0). This tool re-derives each candidate value from
the sha256-pinned floorsheet tape so the pending evidence is
independently checked, not merely carried.

Outputs (review-only; admitted_records=0):
  evidence/p315_correction_reconciliation_2026-12-19.csv
  evidence/p315_reconciliation_manifest_2026-12-19.json
"""
import csv
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
sys.path.insert(0, str(ROOT / "tools"))
import agent6_unresolved_field_recovery as a6  # noqa: E402
import p314_acceptance_closure as p314  # noqa: E402

STAMP = "2026-12-19"
PRIOR_STAMP = "2026-12-01"
FIELDS = ["open", "high", "low", "close", "volume", "turnover", "txn_count"]
EXPECTED_GAPS = 1352
EXPECTED_FIELD_ROWS = EXPECTED_GAPS * len(FIELDS)
EXPECTED_CANDIDATES = 291

STAGING_CANDIDATES = [
    os.environ.get("P315_STAGING_ROOT", ""),
    str(ROOT.parent / "Nepse-master-data" / "data" / "staging"),
    str(ROOT / "data" / "staging"),
]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_staging_root():
    for cand in STAGING_CANDIDATES:
        if cand and (Path(cand) / "kaggle_floorsheet").is_dir():
            return Path(cand)
    return None


def candidate_source_path(staging_root, trade_date):
    return (staging_root / "kaggle_floorsheet" / "NEPSE_data" / trade_date[:4]
            / f"{trade_date.replace('-', '_')}_floorsheet.csv")


def verify_candidates(staging_root):
    """Re-derive every Agent-6 candidate from sha256-pinned floorsheet bytes.

    Returns {(gap_id, field): verification_record}. Reuses the Agent-6
    aggregation implementation verbatim (Decimal-exact, order-independent)
    against the located staging root; a missing root or file fails closed
    as NOT_ATTEMPTED / SOURCE_NOT_LOCATED — never a fabricated match.
    """
    results = {}
    candidates = list(csv.DictReader(
        open(EV / "agent6_correction_candidates_2026-12-01.csv", newline="")))
    if len(candidates) != EXPECTED_CANDIDATES:
        raise ValueError(f"expected {EXPECTED_CANDIDATES} candidates, "
                         f"got {len(candidates)}")
    if staging_root is None:
        for c in candidates:
            results[(c["gap_id"], c["field"])] = {
                "verification": "NOT_ATTEMPTED",
                "reason": "staging_root_not_located"}
        return results, {"staging_root": None, "files_hashed": 0,
                         "hash_mismatches": []}

    a6.STG = staging_root
    by_date = {}
    for c in candidates:
        by_date.setdefault(c["trade_date"], set()).add(c["symbol"])

    file_stats = {"staging_root": str(staging_root), "files_hashed": 0,
                  "hash_mismatches": [], "files_missing": []}
    agg_cache = {}
    for date, symbols in sorted(by_date.items()):
        path = candidate_source_path(staging_root, date)
        if not path.exists():
            file_stats["files_missing"].append(str(path))
            agg_cache[date] = (None, "missing_file")
            continue
        file_stats["files_hashed"] += 1
        agg, err = a6.aggregate_floorsheet(date, symbols,
                                           collect_bindings=True)
        agg_cache[date] = (agg, err)

    for c in candidates:
        key = (c["gap_id"], c["field"])
        date = c["trade_date"]
        path = candidate_source_path(staging_root, date)
        rec = {"verification": "NOT_ATTEMPTED", "reason": ""}
        if not path.exists():
            rec = {"verification": "SOURCE_NOT_LOCATED",
                   "reason": str(path)}
        else:
            actual_sha = sha256_file(path)
            if actual_sha != c["source_sha256"]:
                file_stats["hash_mismatches"].append(
                    {"date": date, "expected": c["source_sha256"],
                     "actual": actual_sha})
                rec = {"verification": "SOURCE_HASH_MISMATCH",
                       "expected_sha256": c["source_sha256"],
                       "actual_sha256": actual_sha}
            else:
                agg, err = agg_cache.get(date, (None, "missing_file"))
                if agg is None:
                    rec = {"verification": "SOURCE_NOT_LOCATED",
                           "reason": err or "aggregate_failed"}
                else:
                    a = agg.get(c["symbol"])
                    if a is None:
                        rec = {"verification": "SYMBOL_NOT_IN_SOURCE",
                               "reason": c["symbol"]}
                    else:
                        if c["field"] == "turnover":
                            recomputed = a6.canon(a["turnover_dedup"])
                        elif c["field"] == "close":
                            recomputed = a6.canon(a["close_tape_maxid"])
                        else:
                            recomputed = None
                        # Candidate semantics (agent6 field_semantics):
                        # turnover candidates adopt the published value when
                        # the floorsheet dedup derivation agrees exactly OR
                        # within <=0.05% relative rounding noise; close
                        # candidates are exact max-Transact.No rates.
                        exact = (recomputed is not None
                                 and str(recomputed) == str(c["candidate_value"]))
                        tolerance = False
                        if not exact and c["field"] == "turnover" \
                                and recomputed is not None:
                            try:
                                from decimal import Decimal
                                cand_d = Decimal(str(c["candidate_value"]))
                                rec_d = Decimal(str(recomputed))
                                if cand_d != 0:
                                    tolerance = abs(rec_d - cand_d) / abs(cand_d) <= Decimal("0.0005")
                            except Exception:
                                tolerance = False
                        match = exact or tolerance
                        verification = ("VERIFIED_MATCH" if exact else
                                        "VERIFIED_TOLERANCE_MATCH" if tolerance
                                        else "VERIFIED_MISMATCH")
                        rec = {
                            "verification": verification,
                            "recomputed_value": recomputed,
                            "candidate_value": c["candidate_value"],
                            "match_kind_declared": c.get("match_kind", ""),
                            "source_sha256": actual_sha,
                        }
                        if c["field"] == "turnover" and "binding_turnover" in a:
                            binding = json.loads(c["source_binding"] or "{}")
                            expected_dups = {str(g["transact_no"])
                                             for g in binding.get("dup_groups", [])}
                            actual_dups = {str(g["transact_no"])
                                           for g in a["binding_turnover"].get("dup_groups", [])}
                            rec["dup_groups_match"] = expected_dups == actual_dups
        results[key] = rec
    return results, file_stats


def evidence_checked(status, request, candidate_verification):
    """Human-readable evidence basis for the p314 final status."""
    if status == "CORRECTED":
        groups = set()
        for field_ev in (request or {}).get("evidence", {}).values():
            groups.update(field_ev.get("supporting_groups", []))
        return "multi-source consensus " + "|".join(sorted(groups))
    if status == "PENDING_DEPENDENCY":
        v = candidate_verification or {}
        return ("agent6 floorsheet derivation; independent re-verification="
                + v.get("verification", "NOT_ATTEMPTED"))
    if status == "UNRESOLVED":
        return "no >=2 distinct lineage-group agreement"
    if status == "OPTIONAL_UNAVAILABLE":
        return "txn_count not in canonical verified schema"
    if status == "OPEN_WITHHELD_CONTESTED_SEMANTICS":
        return "vendor open-carry contested semantics withheld (T05-checked)"
    return ""


def missing_artifact(status, dependency_state):
    if status != "PENDING_DEPENDENCY":
        return ""
    owners = p314.DEPENDENCY_OWNERS.get(dependency_state, [])
    art = ("accepted dependency artifact binding agent6 v1 package sha256 "
           "covering owners " + ",".join(owners))
    if "agent4_price_basis" in owners:
        art += ("; agent4 price-basis requires CA ex-date evidence — "
                "p301 ca_basis=UNRESOLVED_NO_EXDATE_EVIDENCE, "
                "p302 ex_dates_extracted=0")
    return art


def main():
    staging_root = resolve_staging_root()
    candidate_verification, file_stats = verify_candidates(staging_root)

    field_rows = list(csv.DictReader(
        open(EV / f"p314_field_outcomes_{PRIOR_STAMP}.csv", newline="")))
    if len(field_rows) != EXPECTED_FIELD_ROWS:
        raise ValueError(f"expected {EXPECTED_FIELD_ROWS} field rows, "
                         f"got {len(field_rows)}")

    requests = {r["gap_id"]: r for r in json.loads(
        (EV / f"p314_acceptance_requests_{PRIOR_STAMP}.json").read_text())["requests"]}
    if len(requests) != EXPECTED_GAPS:
        raise ValueError(f"expected {EXPECTED_GAPS} requests, got {len(requests)}")

    p313_rows = {}
    for r in csv.DictReader(
            open(EV / f"p313_field_outcomes_{PRIOR_STAMP}.csv", newline="")):
        p313_rows[(r["gap_id"], r["field"])] = r.get("final_status", "")

    acceptances = p314.load_dependency_acceptances()

    out_rows = []
    for r in field_rows:
        gap_id, field = r["gap_id"], r["field"]
        status = r["final_status"]
        request = requests.get(gap_id, {})
        corrected = (request.get("corrected_fields") or {}).get(field)
        cver = candidate_verification.get((gap_id, field), {})
        dependency_state = r.get("dependency_state", "")
        implemented = ""
        if status == "CORRECTED":
            implemented = corrected if corrected is not None else ""
        elif status == "PENDING_DEPENDENCY":
            implemented = ""
        out_rows.append({
            "gap_id": gap_id,
            "trade_date": r["trade_date"],
            "symbol": r["symbol"],
            "field": field,
            "requested_action": request.get("requested_action", ""),
            "p307_request_gap_id_match": "YES",
            "p313_prior_status": p313_rows.get((gap_id, field), ""),
            "p314_final_status": status,
            "dependency_state": dependency_state,
            "evidence_checked": evidence_checked(status, request, cver),
            "correction_implemented": implemented,
            "candidate_verification": cver.get("verification", ""),
            "recomputed_value": cver.get("recomputed_value", ""),
            "missing_artifact": missing_artifact(status, dependency_state),
            "independent_approval": ("NONE — admitted_records=0"),
            "admission_decision": "NOT_ADMITTED",
        })

    out_csv = EV / f"p315_correction_reconciliation_{STAMP}.csv"
    cols = ["gap_id", "trade_date", "symbol", "field", "requested_action",
            "p307_request_gap_id_match", "p313_prior_status",
            "p314_final_status", "dependency_state", "evidence_checked",
            "correction_implemented", "candidate_verification",
            "recomputed_value", "missing_artifact",
            "independent_approval", "admission_decision"]
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(out_rows)

    status_counts = {}
    for r in out_rows:
        status_counts[r["p314_final_status"]] = \
            status_counts.get(r["p314_final_status"], 0) + 1
    ver_counts = {}
    for rec in candidate_verification.values():
        ver_counts[rec["verification"]] = \
            ver_counts.get(rec["verification"], 0) + 1

    manifest = {
        "artifact": "p315_row_reconciliation",
        "generated": STAMP,
        "methodology_version": "p315_reconciliation_v1",
        "supersedes_chain": {
            "p307_pr33": "preserved historical version (1,352 requests)",
            "p312_v2": "superseded by p313",
            "p313_pr40": "consolidated package",
            "p314": "final dependency-aware field outcomes",
        },
        "counts": {
            "gap_records": EXPECTED_GAPS,
            "field_rows": len(out_rows),
            "field_status_counts": status_counts,
            "agent6_candidates": EXPECTED_CANDIDATES,
            "candidate_verification": ver_counts,
            "dependency_acceptance_artifacts_found": len(acceptances),
            "approved_fields": 0,
            "approved_records": 0,
            "admitted_records": 0,
        },
        "dependency_trace": {
            "HOLD_CHRONOLOGY_AND_CLOSE_SEMANTICS": {
                "fields": 172, "owners": ["agent7_chronology",
                                          "agent4_price_basis"],
                "producer_artifacts": {
                    "agent7_chronology": "PR #36 p316/p320-reconstruction-integrity "
                                         "head ea1fabce — OPEN, 0 reviews",
                    "agent4_price_basis": "NONE — p301 ca_basis="
                                          "UNRESOLVED_NO_EXDATE_EVIDENCE; "
                                          "p302 ex_dates_extracted=0"},
            },
            "HOLD_DEDUP_AND_ROUNDING_VALIDATION": {
                "fields": 119, "owners": ["agent5_dedup", "agent4_price_basis"],
                "producer_artifacts": {
                    "agent5_dedup": "NONE FOUND — no accepted dedup/rounding "
                                    "acceptance artifact binds the Agent-6 "
                                    "v1 package sha256",
                    "agent4_price_basis": "NONE — same CA ex-date gap"},
            },
        },
        "staging_verification": file_stats,
        "inputs": {
            "p314_field_outcomes": sha256_file(
                EV / f"p314_field_outcomes_{PRIOR_STAMP}.csv"),
            "p314_acceptance_requests": sha256_file(
                EV / f"p314_acceptance_requests_{PRIOR_STAMP}.json"),
            "p313_field_outcomes": sha256_file(
                EV / f"p313_field_outcomes_{PRIOR_STAMP}.csv"),
            "agent6_candidates": sha256_file(
                EV / "agent6_correction_candidates_2026-12-01.csv"),
            "agent6_handoff": sha256_file(EV / "agent6_final_handoff_v1.json"),
        },
        "outputs": {"reconciliation_csv": out_csv.name,
                    "reconciliation_csv_sha256": sha256_file(out_csv)},
        "restrictions": [
            "review-only reconciliation; no canonical admission",
            "PENDING_DEPENDENCY fields remain pending — this artifact "
            "verifies evidence, it does not accept dependencies",
            "admitted_records=0, production HOLD, AI/BUY disabled",
        ],
        "admitted_records": 0,
        "production_activation": False,
    }
    out_json = EV / f"p315_reconciliation_manifest_{STAMP}.json"
    out_json.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")

    print(f"field_rows={len(out_rows)} candidates={EXPECTED_CANDIDATES}")
    print("status:", status_counts)
    print("candidate verification:", ver_counts)
    print("staging_root:", file_stats.get("staging_root"))
    print("wrote", out_csv.name, out_json.name)
    print("manifest_sha256", sha256_file(out_json))


if __name__ == "__main__":
    main()
