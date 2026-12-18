"""P279: Semantic acceptance harness.
Artifact existence != COMPLETE. Requires schema, hash, timestamp,
input hashes, test evidence and completion criteria per stage.
Distinguishes implementation completion from evidence acceptance."""
import json, hashlib, os, csv
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(".")
EV = ROOT / "evidence"

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()

# Canonical task registry: task -> {artifacts, schema_check, deps}
REGISTRY = {
 "P236_P239_recon_v2": {"deps": [], "artifacts": [
    "p213_reconstructed_ohlcv_v2/_checkpoint.json",
    "p213_reconstructed_ohlcv_v2/_source_selection.csv",
    "p213_reconstructed_ohlcv_v2/_error_ledger.csv"],
    "criteria": "checkpoint has completed dates + input_hashes"},
 "P240_reconciliation": {"deps": ["P236_P239_recon_v2"], "artifacts": [
    "p240_reconciliation_v2.csv"], "criteria": "mutually-exclusive classes"},
 "P242_adversarial_tests": {"deps": [], "artifacts": [],
    "criteria": "test_p242_adversarial.py exits 0"},
 "P244_independent_audit": {"deps": ["P236_P239_recon_v2"], "artifacts": [
    "p244_independent_reconstruction_audit.json"], "criteria": "sampled dates recomputed"},
 "P245_chukul_recovery": {"deps": [], "artifacts": [
    "p245_chukul_recovery_manifest.json"], "criteria": "per-file status"},
 "P246_lineage": {"deps": [], "artifacts": [
    "p246_lineage_audit.json","p246_source_overlap.csv","p246_lineage_graph.json"],
    "criteria": "overlap denominators present"},
 "P247_lifecycle": {"deps": [], "artifacts": ["p247_security_lifecycle_audit.csv"],
    "criteria": "281 securities"},
 "P248_ca_audit": {"deps": [], "artifacts": ["p248_ca_adjustment_readiness.json"],
    "criteria": "readiness != READY without ex-dates"},
 "P249_broker": {"deps": [], "artifacts": ["p249_broker_identity_audit.csv"],
    "criteria": "130 codes, HOLD default"},
 "P250_calendar": {"deps": [], "artifacts": ["p250_pit_integrity.json",
    "p250_calendar_audit.csv","p250_timestamp_audit.csv"], "criteria": "calendar rows"},
 "P251_benchmark": {"deps": ["P236_P239_recon_v2"], "artifacts": [
    "p251_benchmark_results.csv","p251_benchmark_summary.json"], "criteria": "diffs reported"},
 "P252_quality_model": {"deps": [], "artifacts": ["p252_quality_model_v2.json"],
    "criteria": "9 dimensions documented"},
 "P253_eligibility": {"deps": [], "artifacts": ["p253_research_eligibility.csv",
    "p253_eligibility_summary.json"], "criteria": "fail-closed statuses"},
 "P254_scanner_contract": {"deps": ["P253_eligibility"], "artifacts": [
    "p254_scanner_data_contract.json","p254_export_validation.py"], "criteria": "rejection rules"},
 "P255_acceptance": {"deps": ["P253_eligibility","P254_scanner_contract"],
    "artifacts": ["p255_final_acceptance.json","p255_blocker_register.csv"],
    "criteria": "A-J categories"},
 "P256_corrected_audit": {"deps": ["P236_P239_recon_v2"], "artifacts": [
    "p256_independent_audit.json","p256_independent_audit.csv"], "criteria": "20/20 recomputed"},
 "P257_schema_adapter": {"deps": ["P253_eligibility"], "artifacts": [
    "p257_schema_migration_report.json","p257_export_validation.json",
    "p257_canonical_eligibility.csv"], "criteria": "canonical schema"},
 "P258_lifecycle_temporal": {"deps": ["P247_lifecycle"], "artifacts": [
    "p258_lifecycle_temporal_audit.csv","p258_lifecycle_temporal_summary.json"],
    "criteria": "pre-boundary observations flagged"},
 "P259_harness_v1": {"deps": [], "artifacts": ["p259_acceptance.json"],
    "criteria": "stage verification"},
 "P263_benchmark_expanded": {"deps": ["P236_P239_recon_v2"], "artifacts": [
    "p263_full_benchmark.json"], "criteria": "stratified sample"},
 "P264_pit_gate": {"deps": [], "artifacts": ["p264_pit_gate.json"],
    "criteria": "all-date gate"},
 "P265_final_acceptance": {"deps": ["P263_benchmark_expanded","P264_pit_gate"],
    "artifacts": ["p265_final_acceptance.json"], "criteria": "decision + blockers"},
 "P281_chukul_verify": {"deps": ["P245_chukul_recovery"], "artifacts": [
    "p281_chukul_recovery_verification.json","p281_chukul_recovery_validation.csv"],
    "criteria": "10/10 valid"},
}

def artifact_status(rel):
    p = EV / rel
    if not p.exists(): return "MISSING", None
    try:
        st = p.stat()
        return "PRESENT", {"size": st.st_size, "sha256": sha(p),
                           "mtime": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat()}
    except Exception as e:
        return f"UNREADABLE:{e}", None

def evaluate():
    stages = {}
    for task, spec in REGISTRY.items():
        arts = {}
        missing = []
        for a in spec["artifacts"]:
            st, meta = artifact_status(a)
            arts[a] = {"status": st, **(meta or {})}
            if st == "MISSING": missing.append(a)
        # dependency check
        dep_fail = [d for d in spec["deps"] if stages.get(d, {}).get("status") not in ("COMPLETE","ACCEPTED")]
        if missing:
            status = "MISSING_ARTIFACTS"
        elif dep_fail:
            status = "BLOCKED_DEPENDENCY"
        else:
            status = "ARTIFACTS_PRESENT_UNVERIFIED"
        stages[task] = {"status": status, "artifacts": arts,
                        "deps": spec["deps"], "dep_failures": dep_fail,
                        "criteria": spec["criteria"]}
    return stages

if __name__ == "__main__":
    stages = evaluate()
    counts = {}
    for s in stages.values(): counts[s["status"]] = counts.get(s["status"],0)+1
    report = {"task":"P279","generated":datetime.now(timezone.utc).isoformat(),
              "status_counts":counts,"stages":stages,
              "note":"ARTIFACTS_PRESENT_UNVERIFIED != COMPLETE; content criteria require manual/automated verification",
              "admitted_records":0}
    (EV/"p279_acceptance_harness.json").write_text(json.dumps(report,indent=1))
    print(json.dumps(counts))
