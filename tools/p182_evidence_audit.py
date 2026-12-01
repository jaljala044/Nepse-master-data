"""P182 — verify committed P153-P181 evidence artifacts."""
import hashlib, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"

EXPECTED = [
    "p153_historical_inventory_2026-12-01.json",
    "p154_file_integrity_dups_2026-12-01.json",
    "p155_date_session_validation_2026-12-01.json",
    "p156_security_identity_2026-12-01.json",
    "p157_ohlcv_coverage_2026-12-01.json",
    "p158_ohlcv_structural_2026-12-01.json",
    "p159_ohlcv_source_reconciliation_2026-12-01.json",
    "p160_171_corporate_actions_2026-12-01.json",
    "p161_162_floorsheet_validation_2026-12-01.json",
    "p163_official_four_control_2026-12-01.json",
    "p165_168_broker_validation_2026-12-01.json",
    "p172_177_calendar_index_sector_2026-12-01.json",
    "p178_180_provenance_missing_auth_2026-12-01.json",
    "p153_181_master_summary_2026-12-01.json",
]
REQUIRED_FIELDS = ["task", "generated", "admitted_records"]

rows = []
for name in EXPECTED:
    p = EV / name
    rec = {"file": name, "exists": p.exists()}
    if p.exists():
        b = p.read_bytes()
        rec["sha256"] = hashlib.sha256(b).hexdigest()
        rec["bytes"] = len(b)
        try:
            d = json.loads(b)
            rec["valid_json"] = True
            missing = [f for f in REQUIRED_FIELDS if f not in d]
            rec["missing_required_fields"] = missing
            rec["admitted_records"] = d.get("admitted_records")
            rec["generated"] = d.get("generated")
        except json.JSONDecodeError as e:
            rec["valid_json"] = False
            rec["error"] = str(e)
    rows.append(rec)

# extras: any p1xx_2026-12-01 evidence not in expected
extras = sorted(p.name for p in EV.glob("p1*_2026-12-01.json")
                if p.name not in EXPECTED)
manifest = {
    "task": "P182", "generated": "2026-12-01",
    "branch_head_expected": "6631c49329ff347a3d605d6ef2a88249905cb577",
    "artifacts": rows,
    "unreferenced_extras": extras,
    "missing_files": [r["file"] for r in rows if not r["exists"]],
    "invalid_json": [r["file"] for r in rows if r.get("valid_json") is False],
    "admitted_records_nonzero": [r["file"] for r in rows
                                 if r.get("admitted_records") not in (0, None)],
    "coverage_note": "P164 folded into p161_162 floorsheet lifecycle fields; "
                     "P181 not separately evidenced — master summary lists "
                     "tasks P153-P180 only",
    "admitted_records": 0,
}
out = EV / "p182_evidence_artifact_audit_2026-12-01.json"
out.write_text(json.dumps(manifest, indent=1) + "\n")
print(json.dumps({k: manifest[k] for k in
                  ("missing_files", "invalid_json",
                   "admitted_records_nonzero", "unreferenced_extras")}, indent=1))
