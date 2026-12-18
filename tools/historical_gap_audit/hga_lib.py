"""Shared library for the Devin cross-repository historical gap audit.

Audit stamp: 2026-12-07. All outputs are review-only; admitted_records=0.
"""
import csv
import hashlib
import json
import os
import subprocess
from collections import Counter, defaultdict

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
def configured_path(name, default):
    return os.path.abspath(os.path.expanduser(os.environ.get(name, default)))

NEPSE = configured_path("HGA_WORKSPACE", os.path.dirname(REPO_ROOT))
RAW_DATA = configured_path("HGA_RAW_DATA", os.path.join(os.path.dirname(NEPSE), "NEPSE RAW DATA"))
MD_REPO = configured_path("HGA_MASTER_REPO", REPO_ROOT)
AUDIT_WT = configured_path("HGA_AUDIT_WORKTREE", REPO_ROOT)
A3_WT = configured_path("HGA_TURNOVER_WORKTREE", os.path.join(NEPSE, "md-a3-turnover-wt"))
INPUTS = configured_path("HGA_INPUTS", os.path.join(NEPSE, "Temp", "devin_audit_inputs"))
GEN = configured_path("HGA_GENERATION", os.path.join(NEPSE, "release-assets", "generations", "rel-2026-12-05a"))
GEN_06C = configured_path("HGA_GENERATION_06C", os.path.join(NEPSE, "release-assets", "generations", "rel-2026-12-06c-turnover-evidence"))
STORAGE_AUDIT = configured_path("HGA_STORAGE_AUDIT", os.path.join(NEPSE, "storage-audit"))
INVENTORY_SQLITE = configured_path("HGA_INVENTORY_SQLITE", os.path.join(STORAGE_AUDIT, "inventory.sqlite"))
OUT = configured_path("HGA_OUTPUT", os.path.join(AUDIT_WT, "evidence", "historical_gap_audit_2026-12-07"))
# Source-evidence inputs always resolve from the audit worktree, never from OUT,
# so a relocated HGA_OUTPUT cannot hide committed evidence files.
EVIDENCE = configured_path("HGA_EVIDENCE", os.path.join(AUDIT_WT, "evidence"))

AUDIT_START = "2015-01-01"
TODAY = "2026-12-07"
# Latest verified_open session in the qualified calendar (calendar/trading_calendar.csv).
LATEST_QUALIFIED_SESSION = "2026-11-27"

GENERATION_ID = "rel-2026-12-05a"
LEDGER_STAMP = "2026-12-05a"
LEDGER_ROWS = 211311

# Branch/SHA pins used as audit inputs (recorded for reproducibility).
INPUT_PINS = {
    "canonical_ledger": {
        "repo": "jaljala044/Nepse-master-data",
        "branch": "agent8/l4-canonical-release-integration",
        "commit": "49b9e8bf4",
        "path": "evidence/canonical_record_certification_2026-12-05a.csv",
        "local": os.path.join(INPUTS, "canonical_record_certification_2026-12-05a.csv"),
    },
    "turnover_sidecar": {
        "repo": "jaljala044/Nepse-master-data",
        "branch": "agent8/l4-canonical-release-integration",
        "commit": "49b9e8bf4",
        "path": "evidence/canonical_record_turnover_2026-12-05a.csv",
        "local": os.path.join(INPUTS, "canonical_record_turnover_2026-12-05a.csv"),
    },
    "turnover_overlay": {
        "repo": "jaljala044/Nepse-master-data",
        "branch": "agent3/p0-turnover-certification",
        "commit": "d1872f44c",
        "path": "evidence/a3_p0_turnover/turnover_evidence_overlay_2026-12-05a.csv",
        "local": os.path.join(A3_WT, "evidence", "a3_p0_turnover", "turnover_evidence_overlay_2026-12-05a.csv"),
        "sha256": "4c5e84ecf74d097a578f6a1bd2c54c66a1f5eb6e39b7324db486395202809b9a",
    },
    "dedup_history": {
        "repo": "jaljala044/Nepse-master-data",
        "branch": "agent8/l4-canonical-release-integration",
        "commit": "49b9e8bf4",
        "path": "evidence/agent8_deduplicated_research_history_2026-12-04.csv",
        "local": os.path.join(INPUTS, "agent8_deduplicated_research_history_2026-12-04.csv"),
    },
    "floorsheet_reconstructed": {
        "repo": "jaljala044/Nepse-master-data",
        "branch": "agent8/l4-canonical-release-integration",
        "commit": "49b9e8bf4",
        "path": "evidence/agent6_ohlcv_v2_reconstructed_2026-12-03.csv",
        "local": os.path.join(INPUTS, "agent6_ohlcv_v2_reconstructed_2026-12-03.csv"),
    },
    "nonuniverse_histories": {
        "repo": "jaljala044/Nepse-master-data",
        "branch": "agent8/l4-canonical-release-integration",
        "commit": "49b9e8bf4",
        "path": "evidence/agent6_nonuniverse_price_histories_2026-12-03.csv",
        "local": os.path.join(INPUTS, "agent6_nonuniverse_price_histories_2026-12-03.csv"),
    },
}

for name, pin in INPUT_PINS.items():
    pin["local"] = configured_path("HGA_INPUT_" + name.upper(), pin["local"])

GAP_CLASSES = [
    "MISSING_ALL_ACCESSIBLE_SOURCES",
    "AVAILABLE_NOT_IMPORTED",
    "PARTIALLY_AVAILABLE",
    "SOURCE_CONFLICT",
    "CORRUPTED",
    "QUARANTINED",
    "UNAUTHENTICATED",
    "NOT_APPLICABLE",
    "BLOCKED_EXTERNAL",
]


def sha256_file(path, chunk=1 << 22):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(chunk), b""):
            h.update(c)
    return h.hexdigest()


def read_csv(path):
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        return list(csv.DictReader(f))


def write_csv(path, fieldnames, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def json_default(value):
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    return str(value)


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, sort_keys=True, default=json_default)
        f.write("\n")


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", repo, *args], capture_output=True, text=True, check=True
    ).stdout


def load_calendar():
    """Return (dates_info dict, ordered open dates >= AUDIT_START)."""
    rows = read_csv(os.path.join(AUDIT_WT, "calendar", "trading_calendar.csv"))
    info = {}
    opens = []
    for r in rows:
        d = r["date"]
        st = r["status"]
        info[d] = st
        is_open = st in ("verified_open", "verified_exceptional_open", "project_accepted_open")
        if is_open and d >= AUDIT_START:
            opens.append(d)
    opens.sort()
    return info, opens


def year_of(d):
    return int(d[:4])


def gap_row(**kw):
    base = {
        "trading_date": "", "symbol": "", "security_id": "", "missing_data_type": "",
        "missing_field": "", "expected_record_count": "", "actual_record_count": "",
        "missing_record_count": "", "gap_classification": "", "source_repository": "",
        "source_branch": "", "source_commit_sha": "", "source_file_path": "",
        "source_sha256": "", "available_recovery_sources": "", "evidence_reference": "",
        "data_quality": "", "recovery_status": "", "responsible_agent": "",
    }
    base.update({k: ("" if v is None else v) for k, v in kw.items()})
    return base
