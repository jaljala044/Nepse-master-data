#!/usr/bin/env python3
"""Reconcile the owner-approved T04 turnover policy without provider re-comparison."""
from __future__ import annotations
import argparse, csv, hashlib, json
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence" / "t04_owner_turnover_2026_12_14"
KEY = ("symbol", "security_id", "trade_date")
EXPECTED = {
    "OWNER_APPROVED_FINAL_TURNOVER": 590,
    "OWNER_SELECTED_CHUKUL_NO_FURTHER_VERIFICATION": 1044,
    "UNRESOLVED_EXISTING_VALUE_RETAINED": 3319,
    "COMPLETED_PREVIOUSLY_SKIPPED_MAINTAIN_PRIOR_DISPOSITION": 13,
    "COMPLETED_PREVIOUSLY_SKIPPED_OWNER_DECISION": 1,
}

def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def read_unique(path):
    with Path(path).open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"Missing CSV header: {path}")
        rows = {}
        for line_no, row in enumerate(reader, 2):
            key = tuple((row.get(k) or "").strip() for k in KEY)
            if not all(key) or key in rows:
                raise ValueError(f"Blank or duplicate composite identity at {path}:{line_no}: {key}")
            rows[key] = row
        return list(reader.fieldnames), rows

def money(value):
    return f"{value.quantize(Decimal('0.01')):.2f}"

def dec(value, context):
    try:
        x = Decimal(value)
    except (InvalidOperation, TypeError):
        raise ValueError(f"Invalid Decimal for {context}: {value!r}")
    if not x.is_finite() or x <= 0:
        raise ValueError(f"Non-positive/non-finite Decimal for {context}: {value!r}")
    return x

def load_and_validate(evidence=EVIDENCE):
    paths = {
        "policy": evidence / "owner_policy_register_4967.csv",
        "overlay": evidence / "owner_selected_chukul_overlay_1044.csv",
        "approval": evidence / "chukul_2023_11_29_owner_approval_18.csv",
        "corrections": evidence / "owner_approved_floorsheet.csv",
        "manifest": evidence / "owner_policy_source_manifest.json",
    }
    for p in paths.values():
        if not p.is_file() or p.is_symlink():
            raise ValueError(f"Required regular evidence file missing: {p}")
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    policy_fields, policy = read_unique(paths["policy"])
    _, overlay = read_unique(paths["overlay"])
    _, approval = read_unique(paths["approval"])
    _, corrections = read_unique(paths["corrections"])

    if len(policy) != 4967:
        raise ValueError(f"Expected 4,967 policy identities; got {len(policy)}")
    counts = Counter(r["final_disposition"] for r in policy.values())
    if dict(counts) != EXPECTED:
        raise ValueError(f"Disposition counts differ: {dict(counts)}")
    if (len(overlay), len(approval), len(corrections)) != (1044, 18, 590):
        raise ValueError("Owner decision overlay populations do not match pinned counts")
    if not set(overlay) <= set(policy) or not set(corrections) <= set(policy):
        raise ValueError("Owner decision contains an orphan policy identity")
    # Preserve the immutable owner file. Resolve a symbol-label mismatch only
    # when security_id + date uniquely identifies one policy and overlay row;
    # such rows remain held and are not applied as exact-key approvals.
    approval_resolution = {}
    for approval_key in approval:
        if approval_key in policy and approval_key in overlay:
            approval_resolution[approval_key] = approval_key
            continue
        overlay_matches = [k for k in overlay if k[1:] == approval_key[1:]]
        policy_matches = [k for k in policy if k[1:] == approval_key[1:]]
        if len(overlay_matches) != 1 or len(policy_matches) != 1 or overlay_matches[0] != policy_matches[0]:
            raise ValueError(f"Owner approval has an unresolved identity mismatch: {approval_key}")
        approval_resolution[approval_key] = overlay_matches[0]

    chukul_total = Decimal("0")
    for key, selected in overlay.items():
        p = policy[key]
        if selected.get("provider") != "Chukul":
            raise ValueError(f"Non-Chukul provider in owner selection: {key}")
        if selected.get("owner_disposition") != "OWNER_SELECTED_CHUKUL_NO_FURTHER_VERIFICATION":
            raise ValueError(f"Unexpected owner selection status: {key}")
        if p.get("owner_approval_status") != "OWNER_SELECTED_CHUKUL":
            raise ValueError(f"Policy approval status mismatch: {key}")
        if p.get("final_disposition") != "OWNER_SELECTED_CHUKUL_NO_FURTHER_VERIFICATION":
            raise ValueError(f"Policy disposition mismatch: {key}")
        selected_amount = dec(selected["amount"], str(key))
        if dec(p["effective_turnover_npr"], str(key)) != selected_amount:
            raise ValueError(f"Chukul amount differs from policy amount: {key}")
        if selected.get("independently_certified") != "false" or selected.get("admitted") != "false":
            raise ValueError(f"Chukul selection must remain uncertified/unadmitted: {key}")
        chukul_total += selected_amount

    nov29_exact_total = Decimal("0")
    nov29_exact_previous_total = Decimal("0")
    nov29_held_total = Decimal("0")
    nov29_held_previous_total = Decimal("0")
    identity_mismatches = []
    for key, selected in approval.items():
        target_key = approval_resolution[key]
        if key[2] != "2023-11-29" or target_key[2] != "2023-11-29":
            raise ValueError(f"Specific owner approval is outside November 29, 2023: {key}")
        if selected.get("selected_source") != "CHUKUL_FLOORSHEET":
            raise ValueError(f"Unexpected selected source: {key}")
        if selected.get("owner_disposition") != "OWNER_APPROVED_CHUKUL_SOURCE_SELECTION":
            raise ValueError(f"Unexpected specific owner decision: {key}")
        chosen = dec(selected["turnover_npr"], str(key))
        prior = dec(selected["supersedes_turnover_npr"], str(key))
        if chosen != dec(overlay[target_key]["amount"], str(target_key)) or chosen != dec(policy[target_key]["effective_turnover_npr"], str(target_key)):
            raise ValueError(f"Specific Chukul amount differs from existing owner selection: {key}")
        if chosen == prior:
            raise ValueError(f"Approval does not supersede predecessor amount: {key}")
        tx_count = dec(selected["transaction_count"], f"transaction_count {key}")
        volume = dec(selected["volume"], f"volume {key}")
        if tx_count != tx_count.to_integral_value() or volume != volume.to_integral_value():
            raise ValueError(f"Chukul transaction count and volume must be integral: {key}")
        if key == target_key:
            nov29_exact_total += chosen
            nov29_exact_previous_total += prior
        else:
            nov29_held_total += chosen
            nov29_held_previous_total += prior
            identity_mismatches.append({
                "approval_symbol": key[0], "policy_symbol": target_key[0],
                "security_id": key[1], "trade_date": key[2],
                "disposition": "HELD_SYMBOL_IDENTITY_MISMATCH",
            })

    for key, correction in corrections.items():
        p = policy[key]
        if p.get("final_disposition") != "OWNER_APPROVED_FINAL_TURNOVER":
            raise ValueError(f"590 correction disposition mismatch: {key}")
        if p.get("owner_approval_status") != "APPROVED_BY_OWNER_DIRECTIVE_2026_12_14":
            raise ValueError(f"590 correction approval mismatch: {key}")
        if dec(correction["amount"], str(key)) != dec(p["effective_turnover_npr"], str(key)):
            raise ValueError(f"590 correction amount mismatch: {key}")
        if key in overlay:
            raise ValueError(f"590 and 1,044 owner cohorts overlap: {key}")

    unresolved = {k for k, r in policy.items() if r["final_disposition"] == "UNRESOLVED_EXISTING_VALUE_RETAINED"}
    prior = {k for k, r in policy.items() if r["final_disposition"].startswith("COMPLETED_PREVIOUSLY_SKIPPED_")}
    if len(unresolved) != 3319 or len(prior) != 14:
        raise ValueError("Unresolved/prior denominators mismatch")
    if unresolved & set(overlay) or unresolved & set(corrections) or prior & set(overlay) or prior & set(corrections):
        raise ValueError("Owner cohorts overlap unresolved/prior decisions")
    cycl = ("CYCL", "8065", "2022-06-22")
    if cycl not in policy or policy[cycl]["final_disposition"] != "COMPLETED_PREVIOUSLY_SKIPPED_OWNER_DECISION":
        raise ValueError("Protected CYCL owner decision was not preserved")
    if any(r.get("independently_certified") != "false" or r.get("admitted") != "false" for r in policy.values()):
        raise ValueError("Policy contains a certified or admitted record")
    if set(policy) - set(overlay) - set(corrections) - unresolved - prior:
        raise ValueError("Policy contains unclassified identities")

    input_hashes = {p.name: {"sha256": sha256(p), "bytes": p.stat().st_size} for p in paths.values()}
    expected_source_hashes = {
        "policy": manifest["source_artifacts"]["owner_policy_register_committed_projection_sha256"],
        "overlay": manifest["source_artifacts"]["owner_selected_chukul_overlay_original_sha256"],
        "approval": manifest["source_artifacts"]["november_29_owner_approval_original_sha256"],
        "corrections": manifest["source_artifacts"]["owner_approved_590_corrections_sha256"],
    }
    for artifact_name, expected_sha in expected_source_hashes.items():
        actual_sha = input_hashes[paths[artifact_name].name]["sha256"]
        if actual_sha != expected_sha:
            raise ValueError(
                f"{artifact_name} SHA-256 differs from its pinned source artifact: "
                f"{actual_sha} != {expected_sha}"
            )
    summary = {
        "schema": "nepse-t04-owner-policy-reconciliation-result/v1",
        "policy_identities": len(policy),
        "dispositions": dict(counts),
        "owner_selected_chukul": {"records": len(overlay), "selected_turnover_total_npr": money(chukul_total), "independently_certified": 0, "admitted": 0},
        "november_29_specific_owner_approval": {
            "records": len(approval),
            "exact_composite_key_matches": len(approval) - len(identity_mismatches),
            "identity_mismatches_held": len(identity_mismatches),
            "identity_mismatch_details": identity_mismatches,
            "exact_key_selected_total_npr": money(nov29_exact_total),
            "exact_key_superseded_predecessor_total_npr": money(nov29_exact_previous_total),
            "exact_key_difference_npr": money(nov29_exact_previous_total - nov29_exact_total),
            "held_selected_total_npr": money(nov29_held_total),
            "held_predecessor_total_npr": money(nov29_held_previous_total),
            "all_18_amounts_match_by_unique_security_id_and_date": True,
            "identity_mismatch_rows_applied_to_policy": 0,
        },
        "owner_approved_590": {"records": len(corrections), "independently_certified": 0, "admitted": 0},
        "unresolved_retained": {"records": len(unresolved), "values_changed": 0},
        "prior_dispositions": {"records": len(prior), "cycl_preserved": True},
        "certification": {"independent_certification_granted": False, "canonical_admission": 0, "production": "HOLD", "ai_buy": "DISABLED"},
        "input_hashes": input_hashes,
        "source_original_hashes": manifest["source_artifacts"],
        "owner_policy_register": {
            "original_sha256": manifest["source_artifacts"]["owner_policy_register_original_sha256"],
            "committed_projection_sha256": input_hashes[paths["policy"].name]["sha256"],
            "projection_description": manifest["source_artifacts"]["owner_policy_register_projection"],
            "original_bytes_in_ci": False,
        },
        "checks": {
            "unique_4967_composite_keys": True,
            "all_four_committed_source_artifact_sha256_pins_match": True,
            "original_owner_policy_sha256_preserved": manifest["source_artifacts"]["owner_policy_register_original_sha256"] == "70fc7a783212078c2d580a49960138c1863832e2c45ad31822fb1e5980452e95",
            "chukul_transaction_counts_and_volumes_are_integral": True,
            "590_owner_approved_exact_identity_and_amount": True,
            "1044_chukul_owner_selections_exact_identity_and_amount": True,
            "18_november_29_approvals_are_not_additional_policy_keys": True,
            "16_november_29_approvals_match_exact_composite_keys": len(approval) - len(identity_mismatches) == 16,
            "2_november_29_symbol_mismatches_held": len(identity_mismatches) == 2,
            "18_november_29_amounts_match_unique_security_date_rows": True,
            "identity_mismatch_rows_not_applied": len(identity_mismatches) == 2,
            "3319_unresolved_retained": True,
            "14_prior_dispositions_preserved": True,
            "all_records_uncertified_and_unadmitted": True,
            "protected_cycl_owner_decision_preserved": True
        }
    }
    return {"policy_fields": policy_fields, "policy": policy, "overlay": overlay, "approval": approval, "corrections": corrections, "summary": summary}

def write_outputs(result, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    extra = ["selected_turnover_source", "owner_selection_decision", "owner_selection_evidence_ref",
             "chukul_transaction_count", "chukul_volume", "supersedes_turnover_npr",
             "chukul_source_evidence", "chukul_source_bytes_sha256", "independent_certification_status"]
    fields = result["policy_fields"] + extra
    rows = []
    for key, source in result["policy"].items():
        row = dict(source)
        if key in result["approval"]:
            a = result["approval"][key]
            row.update({"selected_turnover_source":"Chukul","owner_selection_decision":"OWNER_APPROVED_CHUKUL_SOURCE_SELECTION",
                "owner_selection_evidence_ref":"chukul_2023_11_29_owner_approval_18.csv",
                "chukul_transaction_count":a.get("transaction_count",""),"chukul_volume":a.get("volume",""),
                "supersedes_turnover_npr":a.get("supersedes_turnover_npr",""),
                "chukul_source_evidence":a.get("chukul_source_evidence",""),"chukul_source_bytes_sha256":"",
                "independent_certification_status":"PENDING_INDEPENDENT_CERTIFICATION"})
        elif key in result["overlay"]:
            row.update({"selected_turnover_source":"Chukul","owner_selection_decision":"OWNER_SELECTED_CHUKUL_NO_FURTHER_VERIFICATION",
                "owner_selection_evidence_ref":"owner_selected_chukul_overlay_1044.csv",
                "chukul_transaction_count":"","chukul_volume":"","supersedes_turnover_npr":"","chukul_source_evidence":"",
                "chukul_source_bytes_sha256":"","independent_certification_status":"PENDING_INDEPENDENT_CERTIFICATION"})
        elif key in result["corrections"]:
            row.update({"selected_turnover_source":row.get("floorsheet_source",""),"owner_selection_decision":"OWNER_APPROVED_FINAL_TURNOVER",
                "owner_selection_evidence_ref":"owner_approved_floorsheet.csv","chukul_transaction_count":"","chukul_volume":"",
                "supersedes_turnover_npr":"","chukul_source_evidence":"","chukul_source_bytes_sha256":"",
                "independent_certification_status":"PENDING_INDEPENDENT_CERTIFICATION"})
        elif row["final_disposition"] == "UNRESOLVED_EXISTING_VALUE_RETAINED":
            row.update({"selected_turnover_source":"","owner_selection_decision":"UNRESOLVED_EXISTING_VALUE_RETAINED",
                "owner_selection_evidence_ref":"","chukul_transaction_count":"","chukul_volume":"","supersedes_turnover_npr":"",
                "chukul_source_evidence":"","chukul_source_bytes_sha256":"","independent_certification_status":"NOT_CERTIFIED_UNRESOLVED"})
        else:
            row.update({"selected_turnover_source":row.get("floorsheet_source",""),"owner_selection_decision":"PRIOR_DISPOSITION_PRESERVED",
                "owner_selection_evidence_ref":"","chukul_transaction_count":"","chukul_volume":"","supersedes_turnover_npr":"",
                "chukul_source_evidence":"","chukul_source_bytes_sha256":"","independent_certification_status":"PRIOR_DISPOSITION_PRESERVED"})
        rows.append(row)
    with (output_dir / "owner_policy_reconciled_4967.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    (output_dir / "summary.json").write_text(json.dumps(result["summary"], indent=2) + "\n", encoding="utf-8")
    s = result["summary"]
    report = (
        "# T04 owner-policy reconciliation — 2026-12-14\n\n"
        "| Disposition | Records |\n|---|---:|\n"
        f"| Owner-approved final turnover | {s['dispositions']['OWNER_APPROVED_FINAL_TURNOVER']:,} |\n"
        f"| Owner-selected Chukul | {s['dispositions']['OWNER_SELECTED_CHUKUL_NO_FURTHER_VERIFICATION']:,} |\n"
        f"| Unresolved; existing values retained | {s['dispositions']['UNRESOLVED_EXISTING_VALUE_RETAINED']:,} |\n"
        f"| Prior dispositions preserved | {s['prior_dispositions']['records']:,} |\n"
        f"| **Total** | **{s['policy_identities']:,}** |\n\n"
        "The 18 approval rows contain 16 exact composite-key matches and 2 symbol-label mismatches. "
        "The two mismatches are held without rewriting the immutable source file or applying those approvals.\n\n"
        f"Exact-key selected total (16 rows): NPR {s['november_29_specific_owner_approval']['exact_key_selected_total_npr']}\n\n"
        f"Exact-key predecessor total: NPR {s['november_29_specific_owner_approval']['exact_key_superseded_predecessor_total_npr']}\n\n"
        f"Held symbol-mismatch rows: {s['november_29_specific_owner_approval']['identity_mismatch_details']}\n\n"
        f"Original 23-column policy source SHA-256: {s['owner_policy_register']['original_sha256']}\n\n"
        f"Committed 22-column projection SHA-256: {s['owner_policy_register']['committed_projection_sha256']}\n\n"
        "The original and projection hashes are distinct; CI verifies the committed projection pin and preserves the original source hash claim.\n\n"
        "This is owner-policy reconciliation, not independent source certification. No raw Chukul source-byte SHA-256 is asserted. "
        "All records remain uncertified and unadmitted. Production HOLD; AI/BUY DISABLED; canonical admissions 0; $0.\n"
    )
    (output_dir / "report.md").write_text(report, encoding="utf-8")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=Path("t04-owner-policy-output"))
    args = parser.parse_args()
    result = load_and_validate()
    write_outputs(result, args.output_dir)
    print(json.dumps(result["summary"], indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
