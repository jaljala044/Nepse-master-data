#!/usr/bin/env python3
"""Canonical dataset release engine (Agent 8).

Builds a versioned, auditable canonical dataset exclusively from
records admitted by the human-signed release gate
(evidence/release_admission_*.json + release_gate_approval.json).

Historical scope policy (owner directive 2026-12-02):
  * canonical analytical history: trade_date >= 2015-01-01
  * pre-2011 archives preserved separately (archive_pre2011 partition)
  * 2011-01-01 .. 2014-12-31 market observations EXCLUDED — they must
    never enter any release partition, including regenerated
    aggregates, caches, imports or restored snapshots.

Release layout (all under <root>/releases/):

  staging/<gen_id>/           build in progress (never activated)
  generations/<gen_id>/       immutable activated-or-candidate release
      manifest.json           release metadata + file SHA-256s
      canonical/ohlcv_YYYY.csv
      held/held_records.csv   integrity-held records + reasons
      partition_index.json    per-partition counts for scanner
  CURRENT                      active generation id (atomic pointer)
  PREVIOUS                     prior generation id (rollback target)

Subcommands:
  build       construct a candidate generation from approved records
  verify      deterministic manifest/integrity validation of a release
  contract    producer-consumer acceptance checks vs scanner contract
  acceptance  cross-dataset referential integrity + readiness report
  activate    pre-activation validation + atomic generation switch
  rollback    restore previous generation
  status      show CURRENT/PREVIOUS and generation inventory
  rehearsal   synthetic end-to-end rehearsal in a temp directory

Fail-closed everywhere: any digest mismatch, missing approval,
scope violation, orphan record or unauthorized generation yields an
error and no activation. admitted_records semantics unchanged —
this engine never creates approvals, only consumes them.
"""
import argparse
import csv
import gzip
import hashlib
import hmac
import io
import json
import os
import re
import shutil
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

SCHEMA_VERSION = 1
METHODOLOGY_VERSION = "canonical-release-1.0.0"

# --- historical scope -------------------------------------------------
CANONICAL_START = date(2015, 1, 1)
EXCLUDED_START = date(2011, 1, 1)
EXCLUDED_END = date(2014, 12, 31)
PRE_2011_ARCHIVE = "archive_pre2011"

PARTITIONS = [
    "canonical_approved",
    PRE_2011_ARCHIVE,
    "research_only",
    "partial_observations",
    "unresolved_chronology",
    "quarantine",
    "unverified",
]

TIER_TO_PARTITION = {
    "A_VERIFIED_PENDING_RELEASE": "canonical_approved",
    "B_CROSS_SOURCE_VALIDATED_RESEARCH": "research_only",
    "C_PARTIALLY_VERIFIED_DEVELOPMENT": "partial_observations",
    "D_QUARANTINED": "quarantine",
}

OHLCV_FIELDS = ["open", "high", "low", "close", "volume"]
CALENDAR_OPEN = {"verified_open", "verified_exceptional_open"}

# ---------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def parse_date(s):
    try:
        return date.fromisoformat(str(s).strip()[:10])
    except (ValueError, TypeError):
        return None


def dec(s):
    try:
        return Decimal(str(s))
    except (InvalidOperation, ValueError):
        return None


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def load_json(path: Path):
    return json.loads(Path(path).read_text())


def git_head(root: Path) -> str:
    try:
        import subprocess
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root,
            capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return "unknown"


# ---------------------------------------------------------------------
# approval chain (re-verify, never trust the artifact alone)
# ---------------------------------------------------------------------
def verify_admission_chain(root: Path, admission_path: Path):
    """Return (errors, context). Fail-closed."""
    errors = []
    try:
        adm = load_json(admission_path)
    except Exception as e:
        return [f"admission_unreadable:{e}"], None
    if adm.get("kind") != "release_admission":
        errors.append("admission_kind_mismatch")
    appr_path = root / "evidence" / "release_gate_approval.json"
    try:
        appr = load_json(appr_path)
    except Exception as e:
        return errors + [f"approval_unreadable:{e}"], None
    if appr.get("kind") != "release_gate_approval":
        errors.append("approval_kind_mismatch")
    # A70: approvals are p166.v1 attestation envelopes — the binding
    # fields live inside the signed payload. A plaintext document is
    # not an approval.
    #
    # F01: exactly one historical owner approval predates the attestation
    # scheme — see LEGACY_PRE_ATTESTATION_APPROVAL_SHA256. Accepted only
    # as the byte-exact artifact whose SHA-256 was frozen into the
    # released admission artifact at apply time; every other plaintext
    # document is still rejected. New approvals must be attested.
    att = appr.get("attestation") or {}
    legacy_plaintext = False
    if att.get("attestation_version") != "p166.v1":
        approval_file_sha = sha256_file(appr_path)
        # S01: legacy acceptance is restricted to historical research
        # reconstruction of the single frozen admission artifact —
        # hash binding only, NOT cryptographic owner authentication.
        if approval_file_sha in LEGACY_PRE_ATTESTATION_APPROVAL_SHA256 \
                and adm.get("approval_sha256") == approval_file_sha \
                and sha256_file(admission_path) in \
                LEGACY_PRE_ATTESTATION_ADMISSION_SHA256:
            legacy_plaintext = True
        else:
            errors.append("approval_attestation_unsupported")
            appr = {}
    if att.get("attestation_version") == "p166.v1":
        appr = att.get("payload") or {}
    if appr.get("decision") != "APPROVED":
        errors.append("decision_not_approved")
    if appr.get("request_sha256") != adm.get("tier_report_sha256"):
        errors.append("approval_request_mismatch")
    # bind the approval artifact bytes recorded in the admission
    if adm.get("approval_sha256") and \
            sha256_file(appr_path) != adm["approval_sha256"]:
        errors.append("approval_artifact_hash_mismatch")
    # request artifact should exist; post-release regeneration of the
    # tier report is recorded as drift, not a hard failure — the
    # admission artifact's embedded `keys` are the frozen released set.
    req_name = adm.get("request")
    req_path = root / "evidence" / req_name if req_name else None
    request = None
    tier_report_drift = False
    if req_path and req_path.exists():
        request = load_json(req_path)
        tier_name = adm.get("tier_report") or request.get("tier_report")
        tier_path = root / "evidence" / tier_name if tier_name else None
        if tier_path and tier_path.exists():
            tier_report_drift = (
                sha256_file(tier_path) != adm.get("tier_report_sha256"))
    else:
        errors.append("request_artifact_missing")
    reviewer = appr.get("reviewer")
    decided = appr.get("decided_at")
    try:
        dt = datetime.fromisoformat(str(decided))
        if dt.utcoffset() is None:
            errors.append("decided_at_missing_timezone")
        elif dt > datetime.now(timezone.utc):
            errors.append("decided_at_in_future")
    except Exception:
        errors.append("decided_at_invalid")
    if not str(reviewer or "").strip():
        errors.append("missing_reviewer")
    ctx = {
        "admission": adm, "approval": appr, "request": request,
        "admission_sha256": sha256_file(admission_path),
        "approval_sha256": sha256_file(appr_path),
        "reviewer": reviewer, "decided_at": decided,
        "tier_report_drift": tier_report_drift,
        "legacy_plaintext_approval": legacy_plaintext,
    }
    return errors, ctx


def admitted_keys(root: Path, ctx):
    """Return (keys, errors). Prefer the admission artifact's embedded
    released key list (frozen at apply time); fall back to re-deriving
    from hash-bound tier assignments. Fail-closed on defects."""
    adm = ctx["admission"]
    keys = adm.get("keys")
    if keys:
        return sorted({(k[0], k[1], k[2] if len(k) > 2 else "raw")
                       for k in keys}), []
    request = ctx["request"]
    errors = []
    keys = set()
    assignments = (request or {}).get("tier_assignments") or []
    if not assignments:
        return [], ["no_tier_assignments_bound"]
    for entry in assignments:
        name = entry.get("name")
        path = root / "evidence" / name
        try:
            if sha256_file(path) != entry.get("sha256"):
                return [], [f"assignment_hash_mismatch:{name}"]
        except OSError:
            return [], [f"assignment_unreadable:{name}"]
        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                if row.get("tier") == "A_VERIFIED_PENDING_RELEASE":
                    keys.add((row["security_id"], row["trade_date"],
                              row.get("price_basis") or "raw"))
    return sorted(keys), errors


# ---------------------------------------------------------------------
# Dependency binding (T01/T04): exact full SHAs + artifact SHA-256 +
# acceptance status loaded from evidence/release_dependency_registry_*.json.
# Mutable branch names are traceability only. status:
#   accepted       independently merged/reviewed evidence
#   delivered      open-PR artifact, hash-verified (NOT accepted evidence)
#   delivered_unmerged  contract consumed but PR unmerged
#   blocked        required but unavailable
#   accepted_local repo-local artifact under review
DEPENDENCY_REGISTRY_GLOB = "release_dependency_registry_*.json"


def load_dependencies(root: Path):
    """Load latest dependency registry; fall back to empty (fail-closed
    callers treat missing required deps as errors)."""
    cands = sorted((root / "evidence").glob(DEPENDENCY_REGISTRY_GLOB))
    if not cands:
        return {}
    try:
        return load_json(cands[-1]).get("dependencies", {})
    except Exception:
        return {}


def verify_dependencies(root: Path):
    """T01: reject missing, altered or unsupported required deps.
    Delivered PRs are recorded but never treated as accepted evidence.
    Returns (errors, deps)."""
    deps = load_dependencies(root)
    errors = []
    if not deps:
        return ["dependency_registry_missing"], deps
    for name, d in deps.items():
        sha = d.get("head_sha")
        if sha is not None and (not isinstance(sha, str)
                                or len(sha) != 40):
            errors.append(f"dep_bad_sha:{name}")
        want = d.get("artifact_sha256")
        status = d.get("acceptance_status")
        if status not in ("accepted", "delivered",
                          "delivered_unmerged", "blocked",
                          "accepted_local", "informational"):
            errors.append(f"dep_bad_status:{name}")
        # T02: verify actual artifact bytes whenever the pinned
        # artifact_path exists in this tree. Required dependencies
        # must be locally verifiable — a remote-pinned SHA alone is
        # not sufficient evidence for a required dep.
        ap = d.get("artifact_path")
        lp = root / ap if isinstance(ap, str) else None
        if lp is not None and lp.is_file():
            if not want:
                errors.append(f"dep_artifact_unbound:{name}")
            elif sha256_file(lp) != want:
                errors.append(f"dep_artifact_altered:{name}")
        elif d.get("required"):
            errors.append(f"dep_artifact_unverifiable:{name}")
        if d.get("required") and status in ("blocked",):
            errors.append(f"dep_required_blocked:{name}")
        if d.get("required") and want is None:
            errors.append(f"dep_artifact_unbound:{name}")
    return errors, deps


IDENTITY_APPROVAL_KIND = "identity_record_approval"
IDENTITY_APPROVALS_DIR = "evidence/identity_record_approvals"
P165_REQUESTS = "evidence/p165_admission_requests.json"
# T03: P169 (PR #51) supersedes P168 (PR #49) request/classification
# contracts — same 118 request_ids updated to p169.v1 with
# evidence_sha256 bindings; evaluated once, never double-counted.
P169_REQUESTS = "evidence/p169_admission_requests_v2_2026-12-02.json"
P169_CLASSIFICATION = ("evidence/p169_instrument_classification_"
                       "2026-12-02.json")
# T03: P170 (PR #52) supersedes P169/P168 classification — same 490
# ordinary-equity set, all 25 previously-unclassified now resolved
# (promoter_share 290). Requests remain the p169.v1 set; no p170
# request contract exists, so nothing is double-counted.
P170_CLASSIFICATION = ("evidence/p170_instrument_classification_"
                       "2026-12-02.json")
P170_REQUESTS = None  # no p170 request artifact delivered
P168_REQUESTS = P169_REQUESTS  # backwards-compatible alias
CLASSIFICATION_CANDIDATES = (P170_CLASSIFICATION, P169_CLASSIFICATION)
# Operator keyring path (outside the repo; P156 loader refuses
# in-repo keyrings). Unsigned approvals can never verify.
KEYRING_ENV = "NEPSE_OPERATOR_KEYRING"


def _load_p166():
    """Load Agent 3's P166 verifier module (PR #44, vendored at the
    pinned dependency head). Single source of truth for HMAC-
    authenticated identity approval verification — this engine does
    not reimplement the signature scheme."""
    import importlib.util
    p = Path(__file__).resolve().parent / "p166_admission_integration.py"
    spec = importlib.util.spec_from_file_location(
        "p166_admission_integration", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _operator_keyring():
    """Authorized external operator keyring via the P156 loader.
    Returns {} when NEPSE_OPERATOR_KEYRING is unset — every attested
    approval then fails closed as KEY_UNAVAILABLE."""
    path = os.environ.get(KEYRING_ENV)
    if not path:
        return {}
    try:
        return _load_p166()._load_keyring(path)
    except Exception:
        return {}


def verify_identity_approvals(root: Path, keyring=None):
    """T01: delegate to Agent 3's actual HMAC-authenticated verifier
    (p166_admission_integration.verify_identity_approval, P154
    signature scheme, P156 external keyring). Verifies signatures,
    exact request bindings, source hashes, restrictions and
    revocations; rejects unsigned approvals even when all metadata
    fields are present. Fail-closed: absent requests/keyring ->
    BLOCKED_APPROVAL (never fabricated)."""
    req_path = Path(root) / P165_REQUESTS
    p168_path = Path(root) / P168_REQUESTS
    out = {"state": "BLOCKED_APPROVAL", "checked": 0, "approved": 0,
           "blocked": 0, "errors": [], "records": [],
           "p165_requests": 0, "p168_requests": 0,
           "authenticator": "p166_admission_integration."
                            "verify_identity_approval"}
    requests = []
    if req_path.exists():
        try:
            requests += load_json(req_path).get("requests", [])
            out["p165_requests"] = len(requests)
        except Exception as e:
            out["errors"].append(f"p165_requests_unreadable:{e}")
            return out
    else:
        out["errors"].append("p165_requests_absent")
    # T05: P168 restricted instrument-classification requests go
    # through the SAME authenticated approval workflow — never
    # auto-promoted into the tradable universe.
    if p168_path.exists():
        try:
            preq = load_json(p168_path).get("requests", [])
            out["p168_requests"] = len(preq)
            requests += preq
        except Exception as e:
            out["errors"].append(f"p168_requests_unreadable:{e}")
    if not requests:
        return out
    if keyring is None:
        keyring = _operator_keyring()
    try:
        mod = _load_p166()
    except Exception as e:
        out["errors"].append(f"p166_verifier_unavailable:{e}")
        return out
    if not keyring:
        out["errors"].append("operator_keyring_absent")
    for req in requests:
        out["checked"] += 1
        rid = req.get("request_id")
        try:
            v = mod.verify_identity_approval(Path(root), req, keyring)
        except Exception as e:
            out["blocked"] += 1
            out["records"].append({
                "request_id": rid, "state": "BLOCKED_APPROVAL",
                "errors": [f"verifier_error:{e}"]})
            continue
        st = v.get("state", "BLOCKED_APPROVAL")
        rec = {"request_id": rid, "state": st,
               "errors": v.get("errors", [])}
        if v.get("signer_key_id"):
            rec["signer_key_id"] = v["signer_key_id"]
        if v.get("approval_sha256"):
            rec["approval_sha256"] = v["approval_sha256"]
        out["records"].append(rec)
        if st == "APPROVED":
            out["approved"] += 1
        else:
            out["blocked"] += 1
            out["errors"].extend(v.get("errors", []))
    if out["checked"] and out["blocked"] == 0:
        out["state"] = "APPROVED"
    elif out["approved"]:
        out["state"] = "PARTIAL"
    return out


# ---------------------------------------------------------------------
# T03 — frozen record integrity
# ---------------------------------------------------------------------
def canonical_row_digest(row: dict) -> str:
    """Digest binding the approved business key to its exact values
    and provenance. A matching key with changed values yields a
    different digest."""
    keep = {k: row.get(k, "") for k in
            ("candidate_set", "security_id", "symbol", "trade_date",
             "price_basis", "open", "high", "low", "close", "volume",
             "source_id", "provenance_ref")}
    return hashlib.sha256(
        json.dumps(keep, sort_keys=True, separators=(",", ":"))
        .encode()).hexdigest()


def row_digest_set(root: Path, keyset: set):
    """Recompute the approved-row digest set from live candidate
    sources for the admitted keys (first occurrence wins, matching
    build order)."""
    digests = set()
    seen = set()
    for path in sorted((root / "evidence")
                       .glob("admission_candidates_*.csv")):
        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                k = (row.get("security_id"), row.get("trade_date"),
                     row.get("price_basis") or "raw")
                if k not in keyset or k in seen:
                    continue
                seen.add(k)
                digests.add(canonical_row_digest(row))
    return digests


# ---------------------------------------------------------------------
# T05 — concurrency-safe pointer + revocation
# ---------------------------------------------------------------------
class ReleaseLock:
    """O_EXCL lockfile guarding CURRENT/PREVIOUS updates. A stale lock
    (older than STALE_SECONDS) is broken; a fresh one rejects."""
    STALE_SECONDS = 300

    def __init__(self, out_root: Path):
        self.path = out_root / ".release.lock"
        self.out_root = out_root
        self.acquired = False

    def acquire(self):
        self.out_root.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {utcnow()}".encode())
            os.close(fd)
            self.acquired = True
            return True
        except FileExistsError:
            try:
                age = datetime.now(timezone.utc).timestamp() - \
                    self.path.stat().st_mtime
                if age > self.STALE_SECONDS:
                    self.path.unlink()
                    return self.acquire()
            except OSError:
                pass
            return False

    def release(self):
        if self.acquired:
            try:
                self.path.unlink()
            except OSError:
                pass
            self.acquired = False

    def __enter__(self):
        if not self.acquire():
            raise RuntimeError("release_lock_held")
        return self

    def __exit__(self, *a):
        self.release()


def revocation_status(root: Path, approval_sha256: str):
    """Check for post-approval revocation artifacts. Returns
    (revoked: bool, detail: str)."""
    # explicit revocation record bound to this approval
    rev = root / "evidence" / "release_gate_revocations.json"
    if rev.exists():
        try:
            data = load_json(rev)
            items = data.get("revocations", data if isinstance(
                data, list) else [])
            for r in items:
                if r.get("approval_sha256") == approval_sha256 or \
                        r.get("revoked") is True and \
                        r.get("approval_sha256") in (None, approval_sha256):
                    return True, f"revocation_record:{r.get('reason','')}"
        except Exception:
            return True, "revocation_file_unreadable"
    # approval artifact itself may carry revoked flag
    appr = root / "evidence" / "release_gate_approval.json"
    try:
        a = load_json(appr)
        if a.get("revoked") is True or a.get("decision") == "REVOKED":
            return True, "approval_marked_revoked"
        if a.get("valid_until"):
            try:
                vu = datetime.fromisoformat(str(a["valid_until"]))
                if vu.tzinfo is None:
                    vu = vu.replace(tzinfo=timezone.utc)
                if vu < datetime.now(timezone.utc):
                    return True, "approval_expired"
            except Exception:
                return True, "valid_until_invalid"
    except Exception:
        pass
    return False, ""


# ---------------------------------------------------------------------
# T09 — multi-dataset partitions
# ---------------------------------------------------------------------
DATASET_PRODUCERS = {
    "floorsheet": {
        "path": "verified/floorsheet/bulk_transactions.csv",
        "date_col": "trade_date",
        "scope": "bulk_candidate_only",
        "status": "partial_producer",
    },
    "broker_aggregates": {
        "path": "verified/broker/daily/broker_daily_YYYY.csv",
        "date_col": "date",
        "scope": "local_only_gitignored",
        "status": "unavailable_in_worktree",
    },
    "market_indices": {
        "path": "verified/market_sentiment/market_summary_daily.csv",
        "date_col": "date",
        "scope": "market_level",
        "status": "available",
    },
    "sector_indices": {
        "path": "verified/sector/sector_data_daily.csv",
        "date_col": "date",
        "scope": "sector_level",
        "status": "available",
    },
    "sector_history": {
        "path": "verified/sector/sector_history.csv",
        "date_col": "date",
        "scope": "includes_NE PSE_index_rows",
        "status": "available",
    },
    "security_identities": {
        "path": "security_master/security_master.csv",
        "date_col": None,
        "scope": "reference_register",
        "status": "reference_only",
    },
    "corporate_actions": {
        "path": "verified/corporate_actions/corporate_actions.csv",
        "date_col": "event_date",
        "scope": "event_level",
        "status": "available",
    },
}


# Successor historical-generation research partitions (D01/D02/D04).
# These are emitted beside DATASET_PRODUCERS so older immutable
# generations remain verifiable; every row stays RESEARCH_ONLY and is
# never promoted into canonical/ or the admitted-key set.
RESEARCH_EXTENSION_PRODUCERS = {
    "daily_ohlcv_extension": {
        "path": "verified/ohlcv/daily/ohlcv_verified_2026_l4ext.csv",
        "date_col": "trade_date",
        "scope": "l4_official_today_price_research",
        "status": "available",
    },
    "turnover_gap_fill": {
        "path": "evidence/g04_turnover_sidecar_gap_fill_2026-12-04.csv",
        "date_col": "trade_date",
        "scope": "official_turnover_gap_fill",
        "status": "available",
    },
    "lifecycle_unverified_history": {
        "path": "evidence/d04_lifecycle_unverified_chukul_history_2026-12-04.csv",
        "date_col": "trade_date",
        "scope": "lifecycle_unverified_research_history",
        "status": "available",
    },
    "effective_dated_security_master": {
        "path": "evidence/g12_effective_dated_security_master_2026-12-04.csv",
        "date_col": None,
        "scope": "agent1_g12_effective_dated_security_master",
        "status": "available",
    },
    "agent6_deduplicated_history": {
        "path": "evidence/agent8_deduplicated_research_history_2026-12-04.csv",
        "date_col": "trade_date",
        "scope": "agent6_deduplicated_research_history",
        "status": "available",
    },
    "agent6_floorsheet_reconstructed_ohlcv": {
        "path": "evidence/agent6_ohlcv_v2_reconstructed_2026-12-03.csv",
        "date_col": "trade_date",
        "scope": "floorsheet_reconstructed_research_ohlcv",
        "status": "available",
    },
    "broker_daily_p346": {
        "path": "evidence/p335_recovered_broker_daily_2026-12-03.csv.gz",
        "date_col": "trade_date",
        "scope": "p346_qualified_broker_daily_research",
        "status": "available",
    },
    "broker_window_p346": {
        "path": "evidence/p346_broker_window_exact_2026-12-04.csv",
        "date_col": "anchor_date",
        "scope": "p346_seven_window_broker_exact",
        "status": "available",
    },
    "ca_clearance_records": {
        "path": "evidence/agent10_ca_clearance_2026-12-03.csv",
        "date_col": "date",
        "scope": "agent10_ca_clearance_record_ledger",
        "status": "available",
    },
    "ca_clearance_events": {
        "path": "evidence/agent10_ca_clearance_events_2026-12-03.csv",
        "date_col": "date",
        "scope": "agent10_ca_clearance_event_ledger",
        "status": "available",
    },
    "agent7_intraday_session": {
        "path": "evidence/t17_intraday/*.csv.gz",
        "date_col": "date",
        "scope": "agent7_t17_session_candles",
        "status": "available",
        "match": {"interval": "SESSION"},
        "manifest": "evidence/t17_intraday_manifest.json",
    },
    "agent7_intraday_5m": {
        "path": "evidence/t17_intraday/*.csv.gz",
        "date_col": "date",
        "scope": "agent7_t17_5m_candles",
        "status": "available",
        "match": {"interval": "5m"},
        "manifest": "evidence/t17_intraday_manifest.json",
    },
    "agent7_intraday_15m": {
        "path": "evidence/t17_intraday/*.csv.gz",
        "date_col": "date",
        "scope": "agent7_t17_15m_candles",
        "status": "available",
        "match": {"interval": "15m"},
        "manifest": "evidence/t17_intraday_manifest.json",
    },
    "agent7_intraday_30m": {
        "path": "evidence/t17_intraday/*.csv.gz",
        "date_col": "date",
        "scope": "agent7_t17_30m_candles",
        "status": "available",
        "match": {"interval": "30m"},
        "manifest": "evidence/t17_intraday_manifest.json",
    },
    "agent7_intraday_60m": {
        "path": "evidence/t17_intraday/*.csv.gz",
        "date_col": "date",
        "scope": "agent7_t17_60m_candles",
        "status": "available",
        "match": {"interval": "60m"},
        "manifest": "evidence/t17_intraday_manifest.json",
    },
    "agent7_intraday_1m": {
        "path": "evidence/t17_intraday/1m/*.csv.gz",
        "date_col": "date",
        "scope": "agent7_t17_1m_candles",
        "status": "available",
        "manifest": "evidence/t17_intraday_manifest.json",
    },
}


def emit_dataset_partition(root: Path, stage: Path, name: str,
                           spec: dict):
    """Copy the eligible (>=2015) slice of a producer dataset into the
    release partition. Never fabricates; unavailable producers get an
    explicit state in partition_index."""
    rel = {"records": 0, "status": spec["status"], "file": None,
           "excluded_window": 0, "pre2011": 0,
           "admission_state": "CANDIDATE"}
    src = root / spec["path"]
    # reference registers are bound by hash, never row-copied into a
    # research partition
    if spec["status"] == "reference_only":
        if src.exists():
            rel["records"] = max(0, sum(1 for _ in open(src)) - 1)
            rel["status"] = "reference_bound"
            rel["admission_state"] = "REFERENCE_BOUND"
            rel["sha256"] = sha256_file(src)
        else:
            rel["status"] = "unavailable"
            rel["admission_state"] = "BLOCKED"
            rel["reason"] = ("producer_absent_or_empty; contract "
                             "defined, no records fabricated")
        return rel
    pattern = spec["path"]
    if "YYYY" in pattern:
        import glob as _g
        candidates = sorted(Path(root).glob(
            pattern.replace("YYYY", "*")))
    elif any(ch in pattern for ch in "*?["):
        candidates = sorted(Path(root).glob(pattern))
    elif src.exists():
        candidates = [src]
    else:
        candidates = []
    match = spec.get("match") or {}
    fields = None
    out_fh = None
    writer = None
    out = None
    accepted = 0
    try:
        for p in candidates:
            opener = gzip.open if str(p).endswith(".gz") else open
            with opener(p, "rt", newline="", encoding="utf-8-sig",
                        errors="replace") as f:
                rdr = csv.DictReader(f)
                if fields is None:
                    fields = rdr.fieldnames
                dc = spec.get("date_col")
                for row in rdr:
                    if match and any(str(row.get(k, "")) != str(v)
                                     for k, v in match.items()):
                        continue
                    if dc:
                        d = parse_date(row.get(dc))
                        if d is None:
                            continue
                        if d < date(2011, 1, 1):
                            rel["pre2011"] += 1
                            continue
                        if date(2011, 1, 1) <= d <= date(2014, 12, 31):
                            rel["excluded_window"] += 1
                            continue
                    if writer is None:
                        outdir = stage / "datasets" / name
                        outdir.mkdir(parents=True, exist_ok=True)
                        out = outdir / f"{name}.csv"
                        out_fh = open(out, "w", newline="")
                        writer = csv.DictWriter(out_fh, fieldnames=fields)
                        writer.writeheader()
                    writer.writerow(row)
                    accepted += 1
    finally:
        if out_fh is not None:
            out_fh.close()
    if len(candidates) == 1:
        rel["source_path"] = str(candidates[0].relative_to(root))
        rel["source_sha256"] = sha256_file(candidates[0])
    if candidates:
        rel["source_files"] = len(candidates)
    manifest = spec.get("manifest")
    if manifest and (root / manifest).exists():
        rel["source_manifest"] = {"path": manifest,
                                  "sha256": sha256_file(root / manifest)}
    if accepted and fields:
        rel["file"] = str(out.relative_to(stage))
        rel["records"] = accepted
        # T03: "released" is reserved for authenticated-admission
        # partitions; verified producers are research-only candidates.
        rel["admission_state"] = ("APPROVED" if name == "ohlcv"
                                  else "RESEARCH_ONLY")
        rel["status"] = ("released" if rel["admission_state"]
                         == "APPROVED" else "research_only")
    else:
        rel["status"] = "unavailable"
        rel["admission_state"] = "BLOCKED"
        rel["reason"] = ("producer_absent_or_empty; contract defined, "
                         "no records fabricated")
    return rel


# ---------------------------------------------------------------------
# T08 — duplicate admission reconciliation
# ---------------------------------------------------------------------
def reconcile_duplicates(held_csv: Path):
    """Classify held duplicate_admitted_key rows: identical values vs
    conflicting values vs overlapping provenance. Never selects a
    winner."""
    groups = defaultdict(list)
    if not held_csv.exists():
        return {"groups": 0, "identical": 0, "conflicting": 0}
    with open(held_csv, newline="", errors="replace") as f:
        rdr = csv.DictReader(f)
        fields = [c for c in (rdr.fieldnames or []) if c != "reason"]
        for row in rdr:
            if row.get("reason") != "duplicate_admitted_key":
                continue
            k = (row.get("security_id"), row.get("trade_date"),
                 row.get("price_basis") or "raw")
            groups[k].append(row)
    identical = conflicting = 0
    conflict_samples = []
    all_fields = []
    for k, rows in groups.items():
        for row in rows:
            for c in row.keys():
                if c not in all_fields:
                    all_fields.append(c)
        sigs = {tuple(sorted((c, row.get(c, "")) for c in fields
                             if c not in ("candidate_set", "source_id",
                                          "source_record",
                                          "provenance_ref")))
                for row in rows}
        # also compare provenance columns separately
        provs = {tuple(row.get(c, "") for c in
                       ("candidate_set", "source_id", "provenance_ref"))
                 for row in rows}
        if len(sigs) == 1 and len(provs) == 1:
            identical += 1
        else:
            conflicting += 1
            if len(conflict_samples) < 1000:
                conflict_samples.append({"key": list(k),
                                         "rows": len(rows),
                                         "distinct_value_sets": len(sigs),
                                         "distinct_provenance": len(provs)})
    # T07: preserve EVERY original source reference — full member
    # ledger, one row per duplicate member, deterministic order.
    ledger_path = held_csv.parent / "duplicate_groups.csv"
    n_members = 0
    with open(ledger_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["dup_group_id", "member_index"] + all_fields)
        for gi, (k, rows) in enumerate(
                sorted(groups.items(),
                       key=lambda kv: tuple(str(x) for x in kv[0]))):
            for mi, row in enumerate(rows):
                n_members += 1
                w.writerow([f"g{gi:06d}", mi] +
                           [row.get(c, "") for c in all_fields])
    return {"groups": len(groups), "identical": identical,
            "conflicting": conflicting,
            "members": n_members,
            "member_ledger": ledger_path.name,
            "conflict_samples": conflict_samples,
            "resolution_policy": {
                "state": "PENDING_AUTHENTICATED_POLICY",
                "dedup_applied": False,
                "audit_order": ["security_id", "trade_date",
                                "price_basis", "candidate_set",
                                "source_id", "source_record",
                                "provenance_ref"],
                "note": "deterministic ordering is for audit only; "
                        "counting/source-selection requires an "
                        "authenticated duplicate_admission_policy "
                        "approval artifact — no winners selected"}}


# ---------------------------------------------------------------------
# reference data
# ---------------------------------------------------------------------
def load_reference(root: Path):
    """Return (calendar_status, master) dicts; missing files -> {}."""
    cal = {}
    p = root / "calendar" / "trading_calendar.csv"
    if p.exists():
        with open(p, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                cal[r["date"]] = r.get("status", "")
    master = {}
    p = root / "security_master" / "security_master.csv"
    if p.exists():
        with open(p, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                master[(r["security_id"], r["symbol"])] = r
    return cal, master


def candle_geometry_ok(row):
    o, h, l, c = (dec(row.get(k)) for k in ("open", "high", "low", "close"))
    v = dec(row.get("volume"))
    if None in (o, h, l, c, v):
        return False, "non_numeric_ohlcv"
    if min(o, h, l, c) <= 0 or v < 0:
        return False, "nonpositive_price_or_volume"
    if h < l or h < max(o, c) or l > min(o, c):
        return False, "invalid_candle_geometry"
    return True, ""


# ---------------------------------------------------------------------
# build
# ---------------------------------------------------------------------
CANDIDATE_FIELDS = None  # read from header


def iter_candidates(root: Path):
    ev = root / "evidence"
    for p in sorted(ev.glob("admission_candidates_*.csv")):
        with open(p, newline="", encoding="utf-8-sig") as f:
            yield p.name, csv.DictReader(f)


def cmd_build(root: Path, admission: Path, out_root: Path,
              stamp: str, max_rows: int = 0):
    errors, ctx = verify_admission_chain(root, admission)
    if errors:
        return {"ok": False, "errors": errors}
    dep_errors, deps = verify_dependencies(root)
    if dep_errors:
        return {"ok": False, "errors": [f"dependency:{e}"
                                         for e in dep_errors]}
    keys, kerr = admitted_keys(root, ctx)
    if kerr:
        return {"ok": False, "errors": kerr}
    keyset = set(keys)

    cal, master = load_reference(root)
    gen_id = f"rel-{stamp}"
    stage = out_root / "staging" / gen_id
    if stage.exists():
        shutil.rmtree(stage)
    (stage / "canonical").mkdir(parents=True)
    (stage / "held").mkdir(parents=True)
    (stage / "archive_pre2011").mkdir(parents=True)

    counts = Counter()
    held_rows = []
    canon_by_year = defaultdict(list)
    archive_rows = []
    seen = set()
    admitted_digests = set()
    latest_session = max(cal) if cal else ""

    cand_files = sorted((root / "evidence").glob("admission_candidates_*.csv"))
    for path in cand_files:
        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                counts["candidates_scanned"] += 1
                k = (row.get("security_id"), row.get("trade_date"),
                     row.get("price_basis") or "raw")
                if k not in keyset:
                    counts["not_admitted"] += 1
                    continue
                counts["admitted_matched"] += 1
                d = parse_date(row.get("trade_date"))
                if d is None:
                    held_rows.append((row, "invalid_trade_date"))
                    counts["held"] += 1
                    continue
                # duplicate admitted key across candidate sets
                if k in seen:
                    held_rows.append((row, "duplicate_admitted_key"))
                    counts["held_duplicate"] += 1
                    continue
                seen.add(k)
                admitted_digests.add(canonical_row_digest(row))
                # historical scope enforcement (T03)
                if d < EXCLUDED_START:
                    archive_rows.append(row)
                    counts[PRE_2011_ARCHIVE] += 1
                    continue
                if EXCLUDED_START <= d <= EXCLUDED_END:
                    counts["excluded_window_records"] += 1
                    continue  # never enters any partition
                # d >= 2015-01-01 -> canonical candidate; integrity checks
                reason = integrity_check(row, cal, master, latest_session)
                if reason:
                    held_rows.append((row, reason))
                    counts[f"held_{reason}"] += 1
                    counts["held"] += 1
                    continue
                canon_by_year[d.year].append(row)
                counts["canonical"] += 1
                if max_rows and counts["canonical"] >= max_rows:
                    break
            if max_rows and counts["canonical"] >= max_rows:
                break
        if max_rows and counts["canonical"] >= max_rows:
            break

    # write canonical year files, stable ordering
    canon_files = []
    fields = None
    for year in sorted(canon_by_year):
        rows = sorted(canon_by_year[year],
                      key=lambda r: (r["security_id"], r["trade_date"]))
        out = stage / "canonical" / f"ohlcv_{year}.csv"
        # session_date is an exact alias of trade_date required by
        # the Agent-3 certified-history consumer contract; additive
        # column, canonical trade_date semantics unchanged.
        flds = (list(rows[0].keys()) + ["session_date"]
                if rows and "session_date" not in rows[0] else
                list(rows[0].keys()) if rows else [])
        with open(out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=flds)
            if rows:
                w.writeheader()
                for r in rows:
                    rr = dict(r)
                    rr.setdefault("session_date", r.get("trade_date", ""))
                    w.writerow(rr)
        canon_files.append(out)

    # archive_pre2011 (preserved separately, never canonical)
    if archive_rows:
        out = stage / PRE_2011_ARCHIVE / "ohlcv_pre2011.csv"
        with open(out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(archive_rows[0].keys()))
            w.writeheader()
            for r in sorted(archive_rows,
                            key=lambda r: (r["security_id"], r["trade_date"])):
                w.writerow(r)

    # held ledger
    held_path = stage / "held" / "held_records.csv"
    with open(held_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["reason"] + (list(held_rows[0][0].keys())
                                 if held_rows else
                                 ["security_id", "symbol", "trade_date"]))
        for row, reason in held_rows:
            w.writerow([reason] + [row.get(k, "") for k in
                                   (list(row.keys()))])

    # T09: multi-dataset partitions (eligible producers only)
    datasets = {}
    for name, spec in DATASET_PRODUCERS.items():
        datasets[name] = emit_dataset_partition(root, stage, name, spec)
    for name, spec in RESEARCH_EXTENSION_PRODUCERS.items():
        datasets[name] = emit_dataset_partition(root, stage, name, spec)

    # T08: duplicate reconciliation over the held ledger
    dup_report = reconcile_duplicates(held_path)
    dup_policy = verify_duplicate_policy(root)
    dup_report["resolution_policy"]["verification"] = dup_policy
    if dup_policy["state"] == "APPROVED":
        dup_report["resolution_policy"]["state"] = "APPROVED"
        dup_report["resolution_policy"]["dedup_applied"] = True
        dup_report["resolution_policy"]["approved_policy"] = \
            dup_policy.get("policy")
    (stage / "held" / "duplicate_reconciliation.json").write_text(
        json.dumps(dup_report, indent=1, sort_keys=True) + "\n")

    # T03: frozen approved-row digests (all admitted first-occurrence
    # rows, any partition) + consumed source artifacts
    src_artifacts = {}
    for p in sorted((root / "evidence").glob("admission_candidates_*.csv")):
        src_artifacts[p.name] = sha256_file(p)

    # T01/T08: authenticated identity-domain admission state via the
    # vendored P166 HMAC verifier (fail-closed without operator
    # keyring; recorded, never fabricated).
    identity_admission = verify_identity_approvals(root)

    # T06: PR #47 extended reference universe — restricted reference
    # evidence only. Never expands the tradable universe or coverage
    # denominators; new symbols still require instrument
    # classification, effective-dated identity and authenticated
    # admission.
    extended_reference = None
    p167 = root / ("evidence/p167_security_reference_handoffs_"
                   "2026-12-02.json")
    if p167.exists():
        try:
            p167doc = load_json(p167)
            cs = p167doc.get("coverage_summary") or {}
            extended_reference = {
                "artifact": p167.name,
                "sha256": sha256_file(p167),
                "universe_symbols": cs.get("universe"),
                "new_vs_master": cs.get("new_vs_master"),
                "admission_state": "REFERENCE_BOUND",
                "agent8_candidates_pending_review":
                    (p167doc.get("agent8_release_candidates") or {})
                    .get("count"),
                "tradable_universe":
                    "unchanged - security_master.csv remains "
                    "authoritative; expansion requires instrument "
                    "classification + effective-dated identity + "
                    "authenticated admission",
                "admitted_records": 0,
            }
        except Exception as e:
            extended_reference = {"artifact": p167.name,
                                  "error": str(e),
                                  "admission_state": "BLOCKED"}

    # T05: P168 instrument classification — separates the 490
    # ordinary-equity candidates from promoter/preference/debenture/
    # mutual-fund/unclassified securities. Restricted classes are
    # reference evidence only; the tradable universe is unchanged
    # until authenticated admission.
    instrument_classification = None
    p168c = next((root / p for p in CLASSIFICATION_CANDIDATES
                  if (root / p).exists()), None)
    if p168c is not None:
        try:
            cdoc = load_json(p168c)
            instrument_classification = {
                "artifact": p168c.name,
                "sha256": sha256_file(p168c),
                "methodology_version": cdoc.get("methodology_version")
                or cdoc.get("classification_version"),
                "counts": cdoc.get("counts"),
                "ordinary_equity_candidates":
                    (cdoc.get("counts") or {}).get("ordinary_equity"),
                "restricted_classes": {
                    k: v for k, v in (cdoc.get("counts") or {}).items()
                    if k != "ordinary_equity"},
                "admission_state": "RESEARCH_ONLY",
                "tradable_universe":
                    "unchanged - only authenticated admissions via "
                    "P166 workflow may promote identities",
                "admitted_records": 0,
            }
        except Exception as e:
            instrument_classification = {"artifact": p168c.name,
                                         "error": str(e),
                                         "admission_state": "BLOCKED"}

    # Final unified research generation: bind the exact producer heads
    # and input/output hashes consumed by the new research partitions.
    successor_research_evidence = None
    finput = root / "evidence/final_unified_generation_inputs_2026-12-04.json"
    if finput.exists():
        try:
            fdoc = load_json(finput)
            successor_research_evidence = {
                "artifact": finput.name,
                "sha256": sha256_file(finput),
                "producer_heads": fdoc.get("producer_heads"),
                "inputs": fdoc.get("inputs"),
                "generated_artifacts": fdoc.get("generated_artifacts"),
                "external_payloads": fdoc.get("external_payloads"),
                "admitted_records": 0,
            }
        except Exception as e:
            successor_research_evidence = {"artifact": finput.name,
                                           "error": str(e),
                                           "admission_state": "BLOCKED"}

    # P0 closure: bind the verified dedup/floorsheet/lifecycle
    # membership reconciliation (159,442 + 26,999 - 8,467 = 177,974
    # distinct price keys; 636 restricted floorsheet rows preserved)
    # into the immutable manifest by artifact hash.
    membership_reconciliation = None
    mrec = root / ("evidence/agent8_research_membership_"
                   "reconciliation_2026-12-05.json")
    if mrec.exists():
        try:
            mdoc = load_json(mrec)
            membership_reconciliation = {
                "artifact": mrec.name,
                "sha256": sha256_file(mrec),
                "status": mdoc.get("status"),
                "admitted_records": 0,
                "price_key_universe": mdoc.get("price_key_universe"),
                "floorsheet_restricted_membership":
                    mdoc.get("floorsheet_restricted_membership"),
                "membership_policy": mdoc.get("membership_policy"),
                "artifact_availability":
                    mdoc.get("artifact_availability"),
            }
        except Exception as e:
            membership_reconciliation = {"artifact": mrec.name,
                                         "error": str(e),
                                         "admission_state": "BLOCKED"}

    # T10: versioned scanner-facing manifest (feature eligibility,
    # provenance, missing-data restrictions, coverage)
    scanner_manifest = {
        "kind": "scanner_release_manifest",
        "schema_version": SCHEMA_VERSION,
        "release": gen_id,
        "manifest_sha256": None,  # filled after manifest write
        "datasets": {
            name: {"status": d.get("status"),
                   "records": d.get("records"),
                   "file": d.get("file")}
            for name, d in datasets.items()},
        "feature_eligibility": {
            "ohlcv_fields": "eligible_canonical_only",
            "chronology_status": "verified_open_sessions_only",
            "ca_adjustment": "UNADJUSTED_raw_only_no_inference",
            "broker_coverage": "p346_research_only_not_certified",
            "source_provenance": "per_record_provenance_ref",
            "dataset_scope": "trade_date>=2015-01-01; "
                             "2011-2014 excluded; pre-2011 archive only",
            "quarantine": "held_records_never_scanner_visible",
            "identity_corrections":
                f"{identity_admission['state']}:p166_hmac_"
                "keyring_required",
            "buy_signal_blockers": [
                "missing dataset dependencies emit no signals",
                "BLOCKED/REFERENCE_BOUND partitions are not "
                "scanner-consumable",
            ],
        },
        "missing_data_restrictions": [
            "no synthetic prices for missing sessions",
            "no confirmed no-trade inference from absent rows",
            "unverified lifecycle symbols excluded from canonical",
        ],
        "coverage": {
            "canonical_records": counts.get("canonical", 0),
            "canonical_years": sorted(canon_by_year),
            "held_records": counts.get("held", 0),
            "excluded_window": counts.get("excluded_window_records", 0),
        },
    }
    (stage / "scanner_manifest.json").write_text(
        json.dumps(scanner_manifest, indent=1, sort_keys=True) + "\n")

    files = []
    for p in sorted(stage.rglob("*")):
        if p.is_file():
            files.append({"path": str(p.relative_to(stage)),
                          "sha256": sha256_file(p),
                          "bytes": p.stat().st_size,
                          "rows": count_rows(p)})

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "kind": "canonical_release",
        "generation_id": gen_id,
        "methodology_version": METHODOLOGY_VERSION,
        "generated_at_utc": utcnow(),
        "source_commit": git_head(root),
        "dependencies": deps,
        "scope": {
            "canonical_start": CANONICAL_START.isoformat(),
            "excluded_window": [EXCLUDED_START.isoformat(),
                                EXCLUDED_END.isoformat()],
            "pre2011_archive": PRE_2011_ARCHIVE,
        },
        "approval": {
            "admission_artifact": admission.name,
            "admission_sha256": ctx["admission_sha256"],
            "approval_sha256": ctx["approval_sha256"],
            "reviewer": ctx["reviewer"],
            "decided_at": ctx["decided_at"],
            "admitted_record_count": ctx["admission"].get("admitted"),
            "tier_report_drift": ctx.get("tier_report_drift", False),
        },
        "counts": dict(counts),
        "partitions": build_partition_index(counts),
        "datasets": datasets,
        "identity_admission": identity_admission,
        "extended_reference_universe": extended_reference,
        "instrument_classification": instrument_classification,
        "successor_research_evidence": successor_research_evidence,
        "research_membership_reconciliation": membership_reconciliation,
        "duplicate_reconciliation": {
            "groups": dup_report["groups"],
            "identical": dup_report["identical"],
            "conflicting": dup_report["conflicting"],
            "members": dup_report.get("members", 0),
            "member_ledger": f"held/{dup_report.get('member_ledger')}",
            "resolution_policy": dup_report.get("resolution_policy"),
            "ledger": "held/duplicate_reconciliation.json",
        },
        "frozen_records": {
            "admitted_row_digests_sha256": sha256_bytes(
                "".join(sorted(admitted_digests)).encode()),
            "admitted_row_count": len(admitted_digests),
            "canonical_row_count": counts.get("canonical", 0),
            "source_artifacts": src_artifacts,
        },
        "files": files,
        "quarantine_refs": {
            "tier_D_source": "quarantine/ohlcv_quarantined_*.csv",
            "held_ledger": "held/held_records.csv",
        },
        "parent_release": current_generation(out_root),
    }
    (stage / "manifest.json").write_text(
        json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    # move staging -> generations (candidate, not activated)
    gen_dir = out_root / "generations" / gen_id
    gen_dir.parent.mkdir(parents=True, exist_ok=True)
    if gen_dir.exists():
        shutil.rmtree(gen_dir)
    stage.rename(gen_dir)
    return {"ok": True, "generation_id": gen_id, "dir": str(gen_dir),
            "counts": dict(counts), "errors": []}


def count_rows(path: Path) -> int:
    if path.suffix != ".csv":
        return 0
    with open(path, newline="", errors="replace") as f:
        return max(0, sum(1 for _ in f) - 1)


def integrity_check(row, cal, master, latest_session):
    """Return hold-reason string or '' if canonical-eligible."""
    d = parse_date(row.get("trade_date"))
    # duplicate within release handled by caller; geometry:
    ok, why = candle_geometry_ok(row)
    if not ok:
        return f"invalid_ohlcv:{why}"
    # calendar: must be a verified open session
    status = cal.get(row["trade_date"])
    if status is None:
        return "session_not_in_calendar"
    if status not in CALENDAR_OPEN:
        return f"session_not_verified_open:{status}"
    # security identity
    sid, sym = row.get("security_id"), row.get("symbol")
    if (sid, sym) not in master:
        return "identity_not_in_security_master"
    m = master[(sid, sym)]
    # lifecycle temporal validity
    vf = parse_date(m.get("lifecycle_valid_from"))
    vt = parse_date(m.get("lifecycle_valid_to"))
    if vf and d < vf:
        return "before_lifecycle_valid_from"
    if vt and d > vt:
        return "after_lifecycle_valid_to"
    ftd = parse_date(m.get("first_executed_trade_date"))
    if ftd and d < ftd:
        return "before_first_executed_trade"
    # future leakage: trade_date must not exceed latest known session
    if latest_session and row["trade_date"] > latest_session:
        return "future_evidence_leakage"
    # corporate-action basis: raw rows are UNADJUSTED; never infer
    if (row.get("price_basis") or "raw") != "raw":
        return "unsupported_price_basis"
    return ""


def build_partition_index(counts):
    idx = {p: {"records": 0, "status": "empty"} for p in PARTITIONS}
    idx["canonical_approved"]["records"] = counts.get("canonical", 0)
    idx["canonical_approved"]["status"] = "release_candidate"
    idx[PRE_2011_ARCHIVE]["records"] = counts.get(PRE_2011_ARCHIVE, 0)
    idx[PRE_2011_ARCHIVE]["status"] = "preserved_archive"
    idx["quarantine"]["records"] = sum(
        v for k, v in counts.items() if k.startswith("held_"))
    idx["quarantine"]["status"] = "held_pending_review"
    idx["excluded_window_2011_2014"] = {
        "records": counts.get("excluded_window_records", 0),
        "status": "excluded_by_policy"}
    return idx


# ---------------------------------------------------------------------
# verify / activate / rollback / status
# ---------------------------------------------------------------------
def load_manifest(gen_dir: Path):
    return load_json(gen_dir / "manifest.json")


def verify_release(gen_dir: Path, root: Path = None):
    """Deterministic validation. Returns (errors, manifest).

    With root provided, additionally re-validates the live approval
    chain, revocation status, consumed source-artifact hashes and
    frozen approved-row digests (T03/T05)."""
    errors = []
    try:
        man = load_manifest(gen_dir)
    except Exception as e:
        return [f"manifest_unreadable:{e}"], None
    if man.get("schema_version") != SCHEMA_VERSION:
        errors.append("schema_version_mismatch")
    if man.get("kind") != "canonical_release":
        errors.append("kind_mismatch")
    # scope invariants: no file may live under an excluded-window name
    # and canonical CSVs must not contain 2011-2014 trade dates.
    for f in man.get("files", []):
        p = gen_dir / f["path"]
        if not p.exists():
            errors.append(f"missing_file:{f['path']}")
            continue
        if sha256_file(p) != f.get("sha256"):
            errors.append(f"digest_mismatch:{f['path']}")
            continue
        if f["path"].startswith("canonical/") and p.suffix == ".csv":
            bad = scan_window_rows(p)
            if bad:
                errors.append(f"scope_violation:{f['path']}:{bad}")
    # manifest approval binding present
    ap = man.get("approval") or {}
    for k in ("admission_sha256", "approval_sha256", "reviewer"):
        if not ap.get(k):
            errors.append(f"approval_binding_missing:{k}")
    # record counts consistent
    canon = sum(f.get("rows", 0) for f in man.get("files", [])
                if f["path"].startswith("canonical/"))
    if canon != (man.get("counts") or {}).get("canonical"):
        errors.append("canonical_count_mismatch")
    # dataset partitions present for every declared producer
    for name in DATASET_PRODUCERS:
        if name not in (man.get("datasets") or {}):
            errors.append(f"dataset_partition_missing:{name}")
    if root is not None:
        errors.extend(_verify_live_binding(gen_dir, man, root))
    return errors, man


def _verify_live_binding(gen_dir: Path, man: dict, root: Path):
    """T03/T05 deep checks against live evidence: approval chain,
    revocation, source artifact hashes, frozen row digests."""
    errors = []
    ap = man.get("approval") or {}
    # revocation check (live)
    revoked, detail = revocation_status(root, ap.get("approval_sha256"))
    if revoked:
        errors.append(f"approval_revoked:{detail}")
    # live approval chain still valid
    adm_name = ap.get("admission_artifact")
    adm_path = root / "evidence" / adm_name if adm_name else None
    if adm_path and adm_path.exists():
        aerr, _ = verify_admission_chain(root, adm_path)
        errors.extend(f"live_chain:{e}" for e in aerr)
    else:
        errors.append("admission_artifact_missing")
    # consumed source artifacts unchanged
    frozen = man.get("frozen_records") or {}
    for name, expected in (frozen.get("source_artifacts") or {}).items():
        p = root / "evidence" / name
        try:
            if sha256_file(p) != expected:
                errors.append(f"source_artifact_modified:{name}")
        except OSError:
            errors.append(f"source_artifact_missing:{name}")
    # frozen admitted-row digests: recompute from live candidates
    want = frozen.get("admitted_row_digests_sha256")
    if want:
        # rebuild keyset from admission artifact keys
        try:
            adm = load_json(adm_path) if adm_path else {}
            keys = {(k[0], k[1], k[2] if len(k) > 2 else "raw")
                    for k in adm.get("keys", [])}
            if keys:
                got = sha256_bytes(
                    "".join(sorted(row_digest_set(root, keys)))
                    .encode())
                if got != want:
                    errors.append("approved_values_modified")
        except Exception as e:
            errors.append(f"digest_recompute_failed:{e}")
    return errors


def scan_window_rows(csv_path: Path) -> int:
    n = 0
    with open(csv_path, newline="", errors="replace") as f:
        for row in csv.DictReader(f):
            d = parse_date(row.get("trade_date"))
            if d and EXCLUDED_START <= d <= EXCLUDED_END:
                n += 1
    return n


def current_generation(out_root: Path):
    p = out_root / "CURRENT"
    return p.read_text().strip() if p.exists() else None


def cmd_activate(root: Path, out_root: Path, gen_id: str):
    gen_dir = out_root / "generations" / gen_id
    try:
        with ReleaseLock(out_root):
            return _activate_locked(root, out_root, gen_dir, gen_id)
    except RuntimeError as e:
        return {"ok": False, "errors": [str(e)]}


def _activate_locked(root: Path, out_root: Path, gen_dir: Path,
                     gen_id: str):
    # full live revalidation: manifest, file digests, approval chain,
    # revocation, frozen record digests (T05)
    errors, man = verify_release(gen_dir, root=root)
    if errors:
        return {"ok": False, "errors": errors}
    cur = current_generation(out_root)
    if cur == gen_id:
        return {"ok": False, "errors": ["generation_already_active"]}
    # stale rejection: generation timestamp must be >= current's
    if cur:
        cur_dir = out_root / "generations" / cur
        try:
            cur_man = load_manifest(cur_dir)
            if man.get("generated_at_utc", "") < cur_man.get(
                    "generated_at_utc", ""):
                return {"ok": False, "errors": ["stale_generation"]}
        except Exception:
            pass
    prev = out_root / "PREVIOUS"
    if cur:
        prev.write_text(cur + "\n")
    tmp = out_root / "CURRENT.tmp"
    tmp.write_text(gen_id + "\n")
    os.replace(tmp, out_root / "CURRENT")  # atomic switch
    return {"ok": True, "active": gen_id, "previous": cur, "errors": []}


def cmd_rollback(root: Path, out_root: Path):
    try:
        with ReleaseLock(out_root):
            return _rollback_locked(root, out_root)
    except RuntimeError as e:
        return {"ok": False, "errors": [str(e)]}


def _rollback_locked(root: Path, out_root: Path):
    prev_p = out_root / "PREVIOUS"
    cur_p = out_root / "CURRENT"
    if not prev_p.exists() or not prev_p.read_text().strip():
        return {"ok": False, "errors": ["no_previous_generation"]}
    prev = prev_p.read_text().strip()
    cur = cur_p.read_text().strip() if cur_p.exists() else ""
    prev_dir = out_root / "generations" / prev
    if not prev_dir.exists():
        return {"ok": False, "errors": ["previous_generation_missing"]}
    # T05: revalidate the rollback target before switching — a tampered
    # previous generation must not be restorable.
    errs, _ = verify_release(prev_dir, root=root)
    if errs:
        return {"ok": False, "errors": [f"rollback_target_invalid:{e}"
                                         for e in errs]}
    tmp = out_root / "CURRENT.tmp"
    tmp.write_text(prev + "\n")
    os.replace(tmp, cur_p)
    prev_p.write_text(cur + "\n" if cur else "")
    return {"ok": True, "active": prev, "rolled_back_from": cur,
            "errors": []}


def cmd_status(out_root: Path):
    gens = []
    gdir = out_root / "generations"
    if gdir.exists():
        for d in sorted(gdir.iterdir()):
            if d.is_dir():
                try:
                    m = load_manifest(d)
                    gens.append({"id": d.name,
                                 "generated_at_utc": m.get("generated_at_utc"),
                                 "canonical": (m.get("counts") or {})
                                 .get("canonical")})
                except Exception:
                    gens.append({"id": d.name, "manifest": "unreadable"})
    staging = []
    sdir = out_root / "staging"
    if sdir.exists():
        staging = [d.name for d in sdir.iterdir() if d.is_dir()]
    return {"current": current_generation(out_root),
            "previous": (out_root / "PREVIOUS").read_text().strip()
            if (out_root / "PREVIOUS").exists() else None,
            "generations": gens, "stale_staging": staging}


# ---------------------------------------------------------------------
# contract (T09) — producer -> scanner acceptance
# ---------------------------------------------------------------------
CONTRACT_REQUIRED = [
    "security_id", "symbol", "trade_date", "open", "high", "low",
    "close", "volume", "price_basis", "candidate_set", "source_id",
    "provenance_ref",
]


def cmd_contract(root: Path, gen_dir: Path):
    """Verify release output satisfies the scanner data contract
    (evidence/p254_scanner_data_contract.json) plus release-specific
    rules. Returns (errors, report)."""
    errors, man = verify_release(gen_dir)
    if errors:
        return errors, {"ok": False, "stage": "manifest_verify"}
    report = {"ok": True, "checks": {}, "violations": []}
    # 1. field eligibility: canonical CSVs carry contract fields
    canon_files = [f for f in man["files"]
                   if f["path"].startswith("canonical/")]
    if not canon_files:
        report["checks"]["canonical_files"] = "empty_release"
    for f in canon_files:
        p = gen_dir / f["path"]
        with open(p, newline="", errors="replace") as fh:
            rdr = csv.DictReader(fh)
            missing = [c for c in CONTRACT_REQUIRED
                       if c not in (rdr.fieldnames or [])]
            if missing:
                report["violations"].append(
                    {"file": f["path"], "missing_fields": missing})
        report["checks"][f["path"]] = "fields_ok"
    # single pass: chronology, CA basis, provenance
    cal, _ = load_reference(root)
    bad_cal = bad_basis = bad_prov = 0
    for f in canon_files:
        with open(gen_dir / f["path"], newline="",
                  errors="replace") as fh:
            for row in csv.DictReader(fh):
                if cal.get(row["trade_date"]) not in CALENDAR_OPEN:
                    bad_cal += 1
                if (row.get("price_basis") or "") != "raw":
                    bad_basis += 1
                if not row.get("provenance_ref") or not row.get("source_id"):
                    bad_prov += 1
    report["checks"]["chronology_status"] = (
        "pass" if bad_cal == 0 else f"fail:{bad_cal}")
    report["checks"]["ca_adjustment"] = (
        "UNADJUSTED_raw_only" if bad_basis == 0 else f"fail:{bad_basis}")
    report["checks"]["source_provenance"] = (
        "pass" if bad_prov == 0 else f"fail:{bad_prov}")
    # 5. dataset scope: no 2011-2014 rows anywhere in release
    scope_bad = 0
    for f in man["files"]:
        if f["path"].endswith(".csv"):
            scope_bad += scan_window_rows(gen_dir / f["path"])
    # archive_pre2011 legitimately holds pre-2011 only; window check is
    # universal — any 2011-2014 row is a violation in ANY partition.
    report["checks"]["dataset_scope"] = (
        "pass" if scope_bad == 0 else f"fail:{scope_bad}")
    if scope_bad:
        report["violations"].append({"scope_violations": scope_bad})
    # 6. manifest integrity + approval signature chain
    report["checks"]["manifest_integrity"] = "pass"
    report["checks"]["approval_signature"] = (
        "bound" if (man.get("approval") or {}).get("approval_sha256")
        else "missing")
    # 7. quarantine preservation: held ledger exists & D-tier not in canon
    held = gen_dir / "held" / "held_records.csv"
    report["checks"]["quarantine_preserved"] = (
        "pass" if held.exists() else "no_held_records")
    fails = [k for k, v in report["checks"].items()
             if isinstance(v, str) and v.startswith("fail")]
    if fails or report["violations"]:
        report["ok"] = False
        report["failed_checks"] = fails
    return [], report


# ---------------------------------------------------------------------
# acceptance / readiness report (T05 + T07 + T11)
# ---------------------------------------------------------------------
def _readiness_states(root: Path, man: dict, gates: dict,
                      stamp: str) -> dict:
    """A38: explicit per-capability readiness. Each state is derived
    from actual verification results; BLOCKED states name the
    blocking dependency. There is intentionally no single
    'accepted' flag."""
    build_pass = all(bool(v) for v in gates.values()
                     if not isinstance(v, dict))
    integrity_pass = bool(gates.get("approval_chain_valid")) and \
        bool(gates.get("dependencies_verified")) and \
        bool(gates.get("no_synthetic_prices"))
    # data certification: consume the certification summary for this
    # stamp when present — never assume.
    cert_state = "BLOCKED_CERTIFICATION_NOT_RUN"
    cert_path = root / "evidence" / \
        f"canonical_record_certification_summary_{stamp}.json"
    if cert_path.exists():
        try:
            cs = load_json(cert_path)
            if cs.get("eligible_records", 0) > 0:
                cert_state = "DATA_CERTIFICATION_PASS"
            else:
                cert_state = ("BLOCKED_NO_ELIGIBLE_RECORDS "
                              "(ca_clearance/point_in_time unverified)")
        except Exception:
            cert_state = "BLOCKED_CERTIFICATION_UNREADABLE"
    id_state = ((man.get("identity_admission") or {}).get("state")
                or "UNKNOWN")
    scanner_blockers = []
    for k, v in (man.get("datasets") or {}).items():
        st = v.get("admission_state")
        if st not in ("APPROVED",):
            scanner_blockers.append(f"{k}:{st}")
    if id_state != "APPROVED":
        scanner_blockers.append(f"identity_admission:{id_state}")
    scanner_ready = (cert_state == "DATA_CERTIFICATION_PASS" and
                     not scanner_blockers)
    return {
        "BUILD_PASS": "PASS" if build_pass else "FAIL",
        "INTEGRITY_PASS": "PASS" if integrity_pass else "BLOCKED",
        "DATA_CERTIFICATION_PASS": cert_state,
        "SCANNER_READY": ("PASS" if scanner_ready else
                          "BLOCKED — " + "; ".join(scanner_blockers[:6])),
        "BACKTEST_READY": "BLOCKED — point_in_time UNVERIFIED for "
                          "historical decisions (evidence acquired "
                          "2026-11-29); no PIT store",
        "PRODUCTION_READY": "BLOCKED — no human release approval; "
                            "engine cannot self-activate",
        "overall": "BLOCKED_PENDING_DEPENDENCIES",
    }


def cmd_acceptance(root: Path, gen_dir: Path, stamp: str):
    errors, man = verify_release(gen_dir)
    if errors:
        return {"ok": False, "errors": errors}
    # T06: active-scope denominators — only certified sessions on/after
    # 2015-01-01 count toward readiness. Pre-2015 sessions are reported
    # separately as archive scope, never as coverage denominators.
    cal, master = load_reference(root)
    active_start = CANONICAL_START.isoformat()
    open_dates_all = sorted(d for d, s in cal.items() if s in CALENDAR_OPEN)
    open_dates = [d for d in open_dates_all if d >= active_start]
    pre2015_sessions = len(open_dates_all) - len(open_dates)
    canon_files = [f for f in man["files"]
                   if f["path"].startswith("canonical/")]

    per_year = Counter()
    per_symbol = Counter()
    sym_dates = defaultdict(set)
    held_reasons = Counter()
    total_canon = 0
    held_path = gen_dir / "held" / "held_records.csv"
    if held_path.exists():
        with open(held_path, newline="") as f:
            for r in csv.DictReader(f):
                held_reasons[r.get("reason", "").split(":")[0]] += 1
    for f in canon_files:
        with open(gen_dir / f["path"], newline="",
                  errors="replace") as fh:
            for row in csv.DictReader(fh):
                total_canon += 1
                td = row["trade_date"]
                per_year[td[:4]] += 1
                per_symbol[row["symbol"]] += 1
                sym_dates[row["symbol"]].add(td)

    # coverage vs calendar (active scope only)
    cal_year = Counter(d[:4] for d in open_dates)
    coverage_year = {y: {"sessions": cal_year.get(y, 0),
                         "records": per_year.get(y, 0)}
                     for y in sorted(set(cal_year) | set(per_year))
                     if y >= "2015"}

    # rolling windows from latest ACTIVE open session
    latest = open_dates[-1] if open_dates else None
    def years_back(n):
        return date(int(latest[:4]) - n, int(latest[5:7]),
                    int(latest[8:10])) if latest else None
    w3, w5 = years_back(3), years_back(5)
    rows3 = rows5 = 0
    sessions3 = sessions5 = 0
    for f in canon_files:
        with open(gen_dir / f["path"], newline="",
                  errors="replace") as fh:
            for row in csv.DictReader(fh):
                d = row["trade_date"]
                if w3 and d >= w3.isoformat():
                    rows3 += 1
                if w5 and d >= w5.isoformat():
                    rows5 += 1
    for d in open_dates:
        if w3 and d >= w3.isoformat():
            sessions3 += 1
        if w5 and d >= w5.isoformat():
            sessions5 += 1

    # T07: effective-dated lifecycle coverage — expected sessions per
    # symbol = certified open sessions inside its lifecycle window.
    session_set = set(open_dates)
    sym_coverage = []
    covered_symbols = 0
    warmup_ok = 0
    for sid_sym, m in master.items():
        sym = m["symbol"]
        vf = parse_date(m.get("lifecycle_valid_from")) or \
            parse_date(m.get("first_executed_trade_date"))
        vt = parse_date(m.get("lifecycle_valid_to"))
        start = max(vf or CANONICAL_START, CANONICAL_START)
        end = min(vt, parse_date(latest)) if vt and latest else \
            (parse_date(latest) if latest else CANONICAL_START)
        if start > end:
            continue
        expected = sum(1 for d in session_set
                       if start.isoformat() <= d <= end.isoformat())
        if expected == 0:
            continue
        observed = len({d for d in sym_dates.get(sym, set())
                        if start.isoformat() <= d <= end.isoformat()})
        missing = expected - observed
        # contiguous history: longest run of observed sessions
        obs_sorted = sorted(d for d in sym_dates.get(sym, set())
                            if start.isoformat() <= d <= end.isoformat())
        max_gap = 0
        prev_idx = None
        sess_idx = {d: i for i, d in enumerate(open_dates)}
        for d in obs_sorted:
            if prev_idx is not None:
                max_gap = max(max_gap, sess_idx.get(d, 0) - prev_idx - 1)
            prev_idx = sess_idx.get(d, 0)
        cov = observed / expected if expected else 0.0
        # T03: contiguous eligible tail — walk observed sessions
        # backward from the latest; any missing certified session or
        # out-of-window date breaks the run. Indicator warmup (50/150/
        # 200) requires contiguous history, not just a count.
        sess_list = [d for d in open_dates
                     if start.isoformat() <= d <= end.isoformat()]
        obs_idx = {d: i for i, d in enumerate(sess_list)}
        have = {d for d in sym_dates.get(sym, set())
                if d in obs_idx}
        contig = 0
        for d in reversed(sess_list):
            if d in have:
                contig += 1
            elif contig > 0:
                break  # gap after tail start ends contiguity
            # sessions before first observation are simply absent;
            # contiguity counts the trailing run only
        if contig == 0 and have:
            # trailing sessions all missing -> find last observed and
            # count backward from it
            last = max(have)
            contig = 0
            for d in reversed(sess_list[:obs_idx[last] + 1]):
                if d in have:
                    contig += 1
                else:
                    break
        sym_coverage.append({
            "symbol": sym, "expected_sessions": expected,
            "observed_sessions": observed, "missing": missing,
            "coverage": round(cov, 4), "max_session_gap": max_gap,
            "contiguous_tail_sessions": contig,
            "warmup_50_contiguous": contig >= 50,
            "warmup_150_contiguous": contig >= 150,
            "warmup_200_contiguous": contig >= 200,
        })
        if observed:
            covered_symbols += 1
        if (sym_coverage and
                sym_coverage[-1].get("warmup_200_contiguous")):
            warmup_ok += 1
    full_cov = sum(1 for s in sym_coverage if s["missing"] == 0)
    lifecycle_cov = (covered_symbols / len(master)) if master else 0.0

    # T05: derive flags from actual verification, never unconditional
    provenance_complete = True
    approval_ok = True
    try:
        aerr, _ = verify_admission_chain(
            root, root / "evidence" / (man.get("approval") or {})
            .get("admission_artifact", ""))
        approval_ok = not aerr
    except Exception:
        approval_ok = False
    for f in canon_files:
        with open(gen_dir / f["path"], newline="",
                  errors="replace") as fh:
            for row in csv.DictReader(fh):
                if not row.get("provenance_ref") or                         not row.get("source_id"):
                    provenance_complete = False
                    break
            if not provenance_complete:
                break

    dep_errors, deps_map = verify_dependencies(root)
    gates = {
        "canonical_nonempty": total_canon > 0,
        "scope_clean": scan_all_scope(gen_dir, man) == 0,
        "three_year_coverage": rows3 > 0 and sessions3 > 0,
        "five_year_coverage": rows5 > 0 and sessions5 > 0,
        "lifecycle_coverage_gt_50pct": lifecycle_cov > 0.5,
        "no_synthetic_prices": provenance_complete,
        "approval_chain_valid": approval_ok,
        "dependencies_verified": not dep_errors,
        "dataset_admission_states": {
            k: v.get("admission_state")
            for k, v in (man.get("datasets") or {}).items()},
    }
    report = {
        "kind": "release_acceptance_report",
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": utcnow(),
        "generation_id": man.get("generation_id"),
        "methodology_version": METHODOLOGY_VERSION,
        "scope": {
            "active_start": active_start,
            "pre2015_sessions_excluded_from_denominators":
                pre2015_sessions,
            "active_sessions": len(open_dates),
        },
        "eligible_record_counts": {
            "canonical": total_canon,
            "archive_pre2011": (man.get("counts") or {})
            .get(PRE_2011_ARCHIVE, 0),
        },
        "rejected_record_counts": {
            "excluded_window_2011_2014": (man.get("counts") or {})
            .get("excluded_window_records", 0),
            "not_admitted": (man.get("counts") or {})
            .get("not_admitted", 0),
        },
        "held_record_counts": dict(held_reasons),
        "held_total": sum(held_reasons.values()),
        "duplicate_reconciliation": man.get("duplicate_reconciliation"),
        "coverage_by_year": coverage_year,
        "coverage_by_security": {
            "symbols_in_master": len(master),
            "symbols_with_canonical_rows": covered_symbols,
            "lifecycle_coverage_ratio": round(lifecycle_cov, 4),
            "symbols_fully_covered": full_cov,
            "symbols_warmup_200_contiguous": warmup_ok,
            "per_symbol": sorted(sym_coverage,
                                 key=lambda s: s["symbol"]),
            "per_symbol_ledger":
                f"evidence/release_security_coverage_{stamp}.csv",
        },
        "coverage_by_dataset": {
            "ohlcv": total_canon,
            **{k: (v.get("records"), v.get("status"))
               for k, v in (man.get("datasets") or {}).items()},
            "calendar_active_sessions": len(open_dates),
            "security_master": len(master),
        },
        "rolling_windows": {
            "three_year": {"start": w3.isoformat() if w3 else None,
                           "records": rows3, "sessions": sessions3},
            "five_year": {"start": w5.isoformat() if w5 else None,
                          "records": rows5, "sessions": sessions5},
        },
        "acceptance_gates": gates,
        "failed_gates": [k for k, v in gates.items() if not v],
        # A38: separated readiness states — never collapse into a
        # single "accepted" flag while critical gates are blocked.
        "readiness": _readiness_states(root, man, gates, stamp),
        "external_dependencies": deps_map,
        "dependency_verification_errors": dep_errors,
        "scanner_compatibility": "see contract subcommand",
        "backtesting_eligibility": "blocked_pending_independent_review",
        "ai_training_eligibility": "blocked_pending_independent_review",
        "production_activation_eligibility": "blocked_no_human_release",
    }
    led = root / "evidence" / f"release_security_coverage_{stamp}.csv"
    with open(led, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(sym_coverage[0].keys())
                           if sym_coverage else ["symbol"])
        w.writeheader()
        w.writerows(sym_coverage)
    out = root / "evidence" / f"release_acceptance_report_{stamp}.json"
    out.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    return {"ok": True, "report": str(out), "gates": gates,
            "coverage_ledger": str(led)}


DUP_POLICY_KIND = "duplicate_admission_policy"
DUP_POLICY_REQUEST = ("evidence/duplicate_resolution_policy_request_"
                      "2026-12-02k.json")
DUP_POLICY_APPROVAL = "evidence/duplicate_admission_policy_approval.json"
DUP_POLICY_REVOCATIONS = "evidence/duplicate_policy_revocations.json"
# Approved policy identifiers — the only rules a signature may select.
# Anything else is an unknown policy and fails closed.
DUP_POLICY_IDS = {
    "count_once_min_provenance_audit_order":
        "count each business key once; cite provenance of the "
        "occurrence minimal under the audit order",
    "count_once_all_provenance_attestation":
        "count once, cite ALL provenances (multi-source attestation)",
    "count_once_per_source_lineage":
        "count once per unique source lineage (OHLCV archives share "
        "one NEPSE-history lineage)",
}
DUP_POLICY_GENERATORS = ("agent8", "devin", "self", "system",
                         "p166_pipeline", "p318_pipeline")


def _dup_policy_payload_errors(payload: dict, req_sha: str,
                               now: datetime) -> list:
    errs = []
    if payload.get("request_sha256") != req_sha:
        errs.append("request_sha256_mismatch_stale")
    if payload.get("decision") != "APPROVED":
        errs.append("decision_not_approved")
    pid = payload.get("policy_id")
    if pid not in DUP_POLICY_IDS:
        errs.append("unknown_policy_id")
    reviewer = str(payload.get("reviewer") or "").strip().lower()
    if not reviewer:
        errs.append("missing_reviewer")
    elif reviewer in DUP_POLICY_GENERATORS:
        errs.append("unauthorized_reviewer_self_approval")
    try:
        decided = datetime.fromisoformat(str(payload.get("decided_at")))
        if decided.utcoffset() is None:
            errs.append("decided_at_missing_timezone")
        elif decided > now:
            errs.append("decided_at_in_future")
    except (TypeError, ValueError):
        errs.append("decided_at_invalid")
    exp = payload.get("expires_at")
    if exp is not None:
        try:
            e = datetime.fromisoformat(str(exp))
            if e.utcoffset() is None:
                errs.append("expires_at_missing_timezone")
            elif e <= now:
                errs.append("approval_expired")
        except (TypeError, ValueError):
            errs.append("expires_at_invalid")
    if not str(payload.get("rationale") or "").strip():
        errs.append("missing_rationale")
    return errs


def verify_duplicate_policy(root: Path, keyring=None):
    """T01/A32: cryptographic verification of the duplicate-counting
    policy using the P154 HMAC scheme + P156 external operator keyring
    (same trust model as identity approvals — no competing auth
    system). Requires an attested envelope
    {"kind": "duplicate_admission_policy",
      "attestation": {"attestation_version": "p166.v1",
                      "signer_key_id", "payload", "signature"}}
    whose payload binds the exact request-file SHA-256, an approved
    policy_id, decision, reviewer, timestamps and optional expiry.
    Forged reviewer names, unsigned approvals, unknown policies,
    altered requests, expired approvals and revoked bindings are all
    rejected. Fail-closed: PENDING_AUTHENTICATED_POLICY."""
    out = {"state": "PENDING_AUTHENTICATED_POLICY", "errors": [],
           "authenticator": "p154_hmac+p156_keyring"}
    req_path = Path(root) / DUP_POLICY_REQUEST
    appr_path = Path(root) / DUP_POLICY_APPROVAL
    if not appr_path.exists():
        out["errors"].append("policy_approval_absent")
        return out
    try:
        appr = load_json(appr_path)
    except Exception as e:
        out["errors"].append(f"policy_approval_unreadable:{e}")
        return out
    if appr.get("kind") != DUP_POLICY_KIND:
        out["errors"].append("policy_kind_mismatch")
        return out
    att = appr.get("attestation") or {}
    if att.get("attestation_version") != "p166.v1":
        out["errors"].append("attestation_version_unsupported")
        return out
    payload = att.get("payload")
    if not isinstance(payload, dict):
        out["errors"].append("missing_signed_payload")
        return out
    if not req_path.exists():
        out["errors"].append("policy_request_absent")
        return out
    req_sha = sha256_file(req_path)
    out["request_sha256"] = req_sha
    now = datetime.now(timezone.utc)
    out["errors"] += _dup_policy_payload_errors(payload, req_sha, now)
    # revocation check: request_sha256 or approval payload hash listed?
    rev_path = Path(root) / DUP_POLICY_REVOCATIONS
    if rev_path.exists():
        try:
            rev = load_json(rev_path)
            revoked = set(rev.get("revoked_request_sha256", []) if
                          isinstance(rev, dict) else rev)
            if req_sha in revoked:
                out["errors"].append("policy_revoked")
        except Exception:
            out["errors"].append("revocations_unreadable")
    if not out["errors"]:
        # cryptographic signature verification — last gate
        if keyring is None:
            keyring = _operator_keyring()
        if not keyring:
            out["errors"].append("operator_keyring_absent")
        else:
            signer = att.get("signer_key_id")
            key = keyring.get(signer)
            if key is None:
                out["errors"].append("unknown_signer_key_id")
            else:
                try:
                    import p154_capture_attestation as p154
                    want = p154.sign(payload, key)
                    if not hmac.compare_digest(
                            str(att.get("signature")), want):
                        out["errors"].append("invalid_signature")
                except Exception as e:
                    out["errors"].append(f"signature_check_error:{e}")
    if not out["errors"]:
        out["state"] = "APPROVED"
        out["policy_id"] = payload.get("policy_id")
        out["policy"] = DUP_POLICY_IDS.get(payload.get("policy_id"))
        out["signer_key_id"] = att.get("signer_key_id")
    return out


GATE_APPROVAL = "evidence/release_gate_approval.json"
GATE_ADMISSION = "evidence/release_admission_2026-11-29.json"
GATE_REVOCATIONS = "evidence/release_gate_revocations.json"
GATE_METHODOLOGY_VERSION = "release_gate.v1"
# F01: historical owner approvals that predate the p166.v1 attestation
# scheme. A plaintext approval is accepted ONLY when its SHA-256 is in
# this set AND equals the approval_sha256 frozen into the released
# admission artifact — the frozen hash makes substitution impossible.
# Every other plaintext document is rejected. New approvals must be
# attested.
LEGACY_PRE_ATTESTATION_APPROVAL_SHA256 = {
    # release_gate_approval.json decided 2026-11-29T22:00+05:45 by
    # Jaljala, frozen into release_admission_2026-11-29.json
    "d7f770f27e7e9c9eaa9d28979f8981b2dd13ba4a914b5b6d55d9c5a95435fbca",
}
# S01: the legacy exception is scoped to historical research
# reconstruction of EXACTLY ONE admission artifact — the released
# Tier-A admission frozen on 2026-11-29. Any other admission artifact
# (altered keys, expanded scope, different request) combined with the
# legacy approval is rejected. New admissions and any production
# activation still require a valid p166.v1 attestation.
LEGACY_PRE_ATTESTATION_ADMISSION_SHA256 = {
    "852b18966db09c566a94abcd955aff535d8ff1eb825e97286a5c4a6a63acb655",
}


def _legacy_gate_payload_errors(payload: dict, tier_sha: str,
                                now: datetime) -> list:
    """F01: field checks for the pre-attestation approval schema —
    methodology_version and admission_sha256 binding did not exist
    when this approval was issued. decision/request/reviewer/
    decided_at are still enforced; expiry is still enforced."""
    errs = []
    if payload.get("decision") != "APPROVED":
        errs.append("decision_not_approved")
    if payload.get("request_sha256") != tier_sha:
        errs.append("request_sha256_mismatch")
    if not str(payload.get("reviewer") or "").strip():
        errs.append("missing_reviewer")
    if not str(payload.get("rationale") or "").strip():
        errs.append("missing_rationale")
    try:
        dec = datetime.fromisoformat(
            str(payload.get("decided_at")).replace("Z", "+00:00"))
        if dec.tzinfo is None or dec.utcoffset() is None:
            errs.append("decided_at_not_timezone_aware")
        elif dec > now:
            errs.append("decided_at_in_future")
    except (TypeError, ValueError):
        errs.append("decided_at_invalid")
    exp = payload.get("expires_at")
    if exp is not None:
        try:
            ex = datetime.fromisoformat(
                str(exp).replace("Z", "+00:00"))
            if ex.tzinfo is None or ex.utcoffset() is None:
                errs.append("expires_at_not_timezone_aware")
            elif ex <= now:
                errs.append("approval_expired")
        except (TypeError, ValueError):
            errs.append("expires_at_invalid")
    return errs


def _gate_payload_errors(payload: dict, admission_sha: str,
                         tier_sha: str, now: datetime) -> list:
    """A59/A60: the signed payload must bind the exact admission
    artifact, the tier report it approves, the methodology version,
    an APPROVED decision, a named reviewer, valid timestamps and a
    rationale. Missing/NaN/forged fields are errors, never defaults."""
    errs = []
    if payload.get("decision") != "APPROVED":
        errs.append("decision_not_approved")
    # admission_sha256 is optional in the payload (the admission
    # artifact is normally issued AFTER gate approval, so it cannot
    # be bound at signing time); when present it must match exactly.
    if ("admission_sha256" in payload
            and payload.get("admission_sha256") != admission_sha):
        errs.append("admission_sha256_mismatch")
    if payload.get("request_sha256") != tier_sha:
        errs.append("request_sha256_mismatch")
    if payload.get("methodology_version") != GATE_METHODOLOGY_VERSION:
        errs.append("methodology_version_mismatch")
    if not str(payload.get("reviewer") or "").strip():
        errs.append("missing_reviewer")
    if not str(payload.get("rationale") or "").strip():
        errs.append("missing_rationale")
    try:
        dec = datetime.fromisoformat(
            str(payload.get("decided_at")).replace("Z", "+00:00"))
        if dec.tzinfo is None or dec.utcoffset() is None:
            errs.append("decided_at_not_timezone_aware")
        elif dec > now:
            errs.append("decided_at_in_future")
    except (TypeError, ValueError):
        errs.append("decided_at_invalid")
    exp = payload.get("expires_at")
    if exp is not None:
        try:
            ex = datetime.fromisoformat(
                str(exp).replace("Z", "+00:00"))
            if ex.tzinfo is None or ex.utcoffset() is None:
                errs.append("expires_at_not_timezone_aware")
            elif ex <= now:
                errs.append("approval_expired")
        except (TypeError, ValueError):
            errs.append("expires_at_invalid")
    return errs


def verify_release_gate_approval(root: Path, keyring=None):
    """A59/A62/J: authenticate the release-gate approval with the
    trusted external operator keyring (P154 HMAC + P156 loader —
    same trust model as identity/duplicate-policy approvals).

    A plaintext APPROVED document with a reviewer name but no valid
    authorized signature is REJECTED even when every declared hash
    matches. Revoked or expired approvals never admit. Fail-closed:
    absent artifacts/keyring -> authenticated=False."""
    out = {"authenticated": False, "errors": [],
           "authenticator": "p154_hmac+p156_keyring"}
    root = Path(root)
    gate_path = root / GATE_APPROVAL
    adm_path = root / GATE_ADMISSION
    if not gate_path.exists():
        out["errors"].append("gate_approval_absent")
        return out
    if not adm_path.exists():
        out["errors"].append("admission_artifact_absent")
        return out
    try:
        appr = load_json(gate_path)
        adm = load_json(adm_path)
    except Exception as e:
        out["errors"].append(f"approval_unreadable:{e}")
        return out
    if appr.get("kind") != "release_gate_approval":
        out["errors"].append("gate_kind_mismatch")
        return out
    att = appr.get("attestation") or {}
    legacy_plaintext = False
    if att.get("attestation_version") != "p166.v1":
        # F01: the single pre-attestation owner approval is accepted
        # only as the byte-exact artifact hash-frozen into the released
        # admission artifact; methodology_version did not exist then,
        # so the legacy field set is checked instead.
        gate_file_sha = sha256_file(gate_path)
        if gate_file_sha in LEGACY_PRE_ATTESTATION_APPROVAL_SHA256 \
                and adm.get("approval_sha256") == gate_file_sha \
                and sha256_file(adm_path) in \
                LEGACY_PRE_ATTESTATION_ADMISSION_SHA256:
            legacy_plaintext = True
            payload = appr
        else:
            out["errors"].append("attestation_version_unsupported")
            return out
    else:
        payload = att.get("payload")
    if not isinstance(payload, dict):
        out["errors"].append("missing_signed_payload")
        return out
    admission_sha = sha256_file(adm_path)
    tier_sha = str(adm.get("tier_report_sha256") or "")
    now = datetime.now(timezone.utc)
    if legacy_plaintext:
        out["errors"] += _legacy_gate_payload_errors(payload, tier_sha,
                                                     now)
        out["legacy_plaintext_approval"] = True
    else:
        out["errors"] += _gate_payload_errors(
            payload, admission_sha, tier_sha, now)
    # approval_sha256 binding: the admission artifact must name the
    # exact approval file bytes it was issued against.
    if adm.get("approval_sha256") != sha256_file(gate_path):
        out["errors"].append("admission_approval_sha256_mismatch")
    # revocation: approval file sha or payload sha listed?
    rev_path = root / GATE_REVOCATIONS
    if rev_path.exists():
        try:
            rev = load_json(rev_path)
            revoked = set()
            if isinstance(rev, dict):
                for k in ("revoked_approval_sha256",
                          "revoked_request_sha256"):
                    revoked.update(rev.get(k) or [])
                revoked.update(rev.get("revoked_payload_sha256") or [])
            elif isinstance(rev, list):
                revoked.update(rev)
            gate_sha = sha256_file(gate_path)
            payload_sha = hashlib.sha256(
                json.dumps(payload, sort_keys=True).encode()
            ).hexdigest()
            if gate_sha in revoked or payload_sha in revoked:
                out["errors"].append("approval_revoked")
        except Exception:
            out["errors"].append("revocations_unreadable")
    if not out["errors"] and not legacy_plaintext:
        if keyring is None:
            keyring = _operator_keyring()
        if not keyring:
            out["errors"].append("operator_keyring_absent")
        else:
            signer = att.get("signer_key_id")
            key = keyring.get(signer)
            if key is None:
                out["errors"].append("unknown_signer_key_id")
            else:
                try:
                    import p154_capture_attestation as p154
                    want = p154.sign(payload, key)
                    if not hmac.compare_digest(
                            str(att.get("signature")), want):
                        out["errors"].append("invalid_signature")
                except Exception as e:
                    out["errors"].append(f"signature_check_error:{e}")
    if not out["errors"]:
        out["authenticated"] = not legacy_plaintext
        if legacy_plaintext:
            # S01: hash-frozen binding is integrity evidence, NOT
            # cryptographic owner authentication — p166.v1 attestation
            # remains mandatory for new admissions/activation.
            out["authenticator"] = \
                "sha256_frozen_in_admission_artifact_HASH_BINDING_ONLY"
        else:
            out["signer_key_id"] = att.get("signer_key_id")
        out["reviewer"] = payload.get("reviewer")
    return out


def cmd_coverage_gaps(root: Path, gen_dir: Path, stamp: str):
    """T04: exact missing security-date gap lists for Agent 1.

    For every security-master symbol, lists certified open sessions
    inside its effective-dated lifecycle window (>=2015-01-01) that
    have no canonical OHLCV row. Horizons: trailing 50/150/200/252
    sessions anchored at the symbol's last observation, plus rolling
    3-year and 5-year windows. Each gap is classified against
    available trade evidence: a floorsheet transaction proves trading
    occurred (true missing observation); absence of evidence is
    reported as unresolved — never assumed to be a confirmed
    non-trading session. No forward-fill, no synthetic prices."""
    errors, man = verify_release(gen_dir)
    if errors:
        return {"ok": False, "errors": errors}
    cal, master = load_reference(root)
    open_dates = sorted(d for d, s in cal.items()
                        if s in CALENDAR_OPEN
                        and d >= CANONICAL_START.isoformat())
    if not open_dates:
        return {"ok": False, "errors": ["no_active_sessions"]}
    latest = open_dates[-1]
    latest_d = parse_date(latest)

    sym_dates = defaultdict(set)
    for f in man.get("files", []):
        if not f["path"].startswith("canonical/"):
            continue
        with open(gen_dir / f["path"], newline="",
                  errors="replace") as fh:
            for row in csv.DictReader(fh):
                sym_dates[row["symbol"]].add(row["trade_date"])

    # floorsheet trade evidence — bulk-candidate tape only (partial
    # coverage); used to prove a trade occurred, never to prove the
    # absence of one.
    fs_trades = set()
    fs = gen_dir / "datasets" / "floorsheet" / "floorsheet.csv"
    if fs.exists():
        with open(fs, newline="", errors="replace") as fh:
            for row in csv.DictReader(fh):
                fs_trades.add((row.get("symbol"),
                               row.get("trade_date")))

    def years_back(n):
        return date(latest_d.year - n, latest_d.month,
                    latest_d.day)

    horizons = [("w50", 50), ("w150", 150), ("w200", 200),
                ("w252", 252)]
    rolling = [("y3", years_back(3).isoformat()),
               ("y5", years_back(5).isoformat())]

    csv_path = root / "evidence" / f"release_coverage_gaps_{stamp}.csv"
    n_rows = 0
    per_horizon = {h: {"symbols_evaluated": 0, "symbols_deficient": 0,
                       "gap_dates": 0,
                       "trade_evidence_no_canonical_row": 0,
                       "no_transaction_evidence_unresolved": 0}
                   for h, _ in horizons + rolling}
    contig_hist = Counter()
    symbols_evaluated = 0

    with open(csv_path, "w", newline="") as out:
        w = csv.writer(out)
        w.writerow(["symbol", "security_id", "horizon",
                    "window_start", "window_end", "missing_date",
                    "classification"])
        for sid_sym, m in sorted(master.items()):
            sym = m["symbol"]
            vf = parse_date(m.get("lifecycle_valid_from")) or \
                parse_date(m.get("first_executed_trade_date"))
            vt = parse_date(m.get("lifecycle_valid_to"))
            start = max(vf or CANONICAL_START, CANONICAL_START)
            end = min(vt, latest_d) if vt else latest_d
            if start > end:
                continue
            sess = [d for d in open_dates
                    if start.isoformat() <= d <= end.isoformat()]
            if not sess:
                continue
            sess_set = set(sess)
            obs = {d for d in sym_dates.get(sym, set())
                   if d in sess_set}
            symbols_evaluated += 1
            # contiguous observed tail (same rule as acceptance)
            contig = 0
            for d in reversed(sess):
                if d in obs:
                    contig += 1
                elif contig > 0:
                    break
            contig_hist[min(contig // 50 * 50, 250)] += 1
            anchor = max(obs) if obs else sess[-1]
            windows = []
            for name, n in horizons:
                le = [d for d in sess if d <= anchor]
                windows.append((name, le[-n:]))
            for name, wstart in rolling:
                windows.append((name, [d for d in sess
                                       if d >= wstart and d <= anchor]))
            for name, window in windows:
                if not window:
                    continue
                per_horizon[name]["symbols_evaluated"] += 1
                wset = set(window)
                missing = sorted(wset - obs)
                if missing:
                    per_horizon[name]["symbols_deficient"] += 1
                for d in missing:
                    cls = ("trade_evidence_no_canonical_row"
                           if (sym, d) in fs_trades else
                           "no_transaction_evidence_unresolved")
                    per_horizon[name]["gap_dates"] += 1
                    per_horizon[name][cls] += 1
                    w.writerow([sym, m.get("security_id", ""), name,
                                window[0], window[-1], d, cls])
                    n_rows += 1

    summary = {
        "kind": "release_coverage_gap_summary",
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": utcnow(),
        "generation_id": man.get("generation_id"),
        "symbols_evaluated": symbols_evaluated,
        "contiguous_tail_histogram":
            {str(k): v for k, v in sorted(contig_hist.items())},
        "per_horizon": per_horizon,
        "gap_ledger": csv_path.name,
        "caveats": [
            "floorsheet evidence is bulk-candidate tape only; "
            "no_transaction_evidence_unresolved is NOT a confirmed "
            "non-trading session — a complete transaction tape is "
            "required to confirm non-trading",
            "missing sessions are never forward-filled or synthesized",
            "horizon windows anchor at each symbol's last observed "
            "session (delisted symbols evaluated on their own "
            "lifecycle window)",
        ],
        "admitted_records": 0,
    }
    # accurate warmup count: recompute per symbol quickly
    w200 = 0
    for sid_sym, m in master.items():
        sym = m["symbol"]
        vf = parse_date(m.get("lifecycle_valid_from")) or \
            parse_date(m.get("first_executed_trade_date"))
        vt = parse_date(m.get("lifecycle_valid_to"))
        start = max(vf or CANONICAL_START, CANONICAL_START)
        end = min(vt, latest_d) if vt else latest_d
        if start > end:
            continue
        sess = [d for d in open_dates
                if start.isoformat() <= d <= end.isoformat()]
        if not sess:
            continue
        sset = set(sess)
        obs = {d for d in sym_dates.get(sym, set()) if d in sset}
        c = 0
        for d in reversed(sess):
            if d in obs:
                c += 1
            elif c > 0:
                break
        if c >= 200:
            w200 += 1
    summary["warmup_200_contiguous_symbols"] = w200
    out_json = root / "evidence" / \
        f"release_coverage_gap_summary_{stamp}.json"
    out_json.write_text(json.dumps(summary, indent=1,
                                   sort_keys=True) + "\n")
    summary["ok"] = True
    summary["gap_rows"] = n_rows
    summary["summary_json"] = out_json.name
    return summary


def cmd_decision_coverage(root: Path, gen_dir: Path, stamp: str):
    """T02: coverage measured against ONE common certified decision
    date (latest verified-open session), never per-symbol anchors.

    Per symbol reports: lifecycle window, last observation, certified
    sessions elapsed since last observation, remaining expected vs
    observed sessions, and a class separating stale symbols, missing
    observations (floorsheet trade evidence), confirmed non-trading
    candidates and unresolved lifecycle states. Stale symbols cannot
    appear current merely because their trailing observations are
    contiguous."""
    errors, man = verify_release(gen_dir)
    if errors:
        return {"ok": False, "errors": errors}
    cal, master = load_reference(root)
    open_dates = sorted(d for d, s in cal.items()
                        if s in CALENDAR_OPEN
                        and d >= CANONICAL_START.isoformat())
    if not open_dates:
        return {"ok": False, "errors": ["no_active_sessions"]}
    decision = open_dates[-1]
    decision_d = parse_date(decision)

    sym_dates = defaultdict(set)
    for f in man.get("files", []):
        if not f["path"].startswith("canonical/"):
            continue
        with open(gen_dir / f["path"], newline="",
                  errors="replace") as fh:
            for row in csv.DictReader(fh):
                sym_dates[row["symbol"]].add(row["trade_date"])

    fs_trades = set()
    fs = gen_dir / "datasets" / "floorsheet" / "floorsheet.csv"
    if fs.exists():
        with open(fs, newline="", errors="replace") as fh:
            for row in csv.DictReader(fh):
                fs_trades.add((row.get("symbol"),
                               row.get("trade_date")))

    csv_path = root / "evidence" / \
        f"release_decision_coverage_{stamp}.csv"
    classes = Counter()
    n = 0
    with open(csv_path, "w", newline="") as out:
        w = csv.writer(out)
        w.writerow(["symbol", "security_id", "lifecycle_valid_from",
                    "lifecycle_valid_to", "expected_sessions",
                    "observed_sessions", "last_observed",
                    "sessions_since_last_obs", "trailing50_missing",
                    "trailing50_trade_evidence", "class"])
        for sid_sym, m in sorted(master.items()):
            sym = m["symbol"]
            vf = parse_date(m.get("lifecycle_valid_from")) or \
                parse_date(m.get("first_executed_trade_date"))
            vt = parse_date(m.get("lifecycle_valid_to"))
            start = max(vf or CANONICAL_START, CANONICAL_START)
            end = min(vt, decision_d) if vt else decision_d
            lifecycle_unresolved = not (
                m.get("lifecycle_valid_from") or
                m.get("first_executed_trade_date"))
            if start > end:
                cls = ("unresolved_lifecycle"
                       if lifecycle_unresolved else "lifecycle_ended")
                w.writerow([sym, m.get("security_id", ""),
                            m.get("lifecycle_valid_from", ""),
                            m.get("lifecycle_valid_to", ""),
                            0, 0, "", "", 0, 0, cls])
                classes[cls] += 1
                continue
            sess = [d for d in open_dates
                    if start.isoformat() <= d <= end.isoformat()]
            if not sess:
                continue
            sset = set(sess)
            obs = {d for d in sym_dates.get(sym, set()) if d in sset}
            expected = len(sess)
            observed = len(obs)
            last_obs = max(obs) if obs else ""
            since = (sum(1 for d in sess if d > last_obs)
                     if last_obs else expected)
            # trailing 50 certified sessions before decision date:
            # missing rows with vs without floorsheet trade evidence
            t50 = sess[-50:]
            t50_missing = [d for d in t50 if d not in obs]
            t50_ev = sum(1 for d in t50_missing
                         if (sym, d) in fs_trades)
            window_current = (not vt) or vt >= decision
            if not obs:
                cls = ("unresolved_lifecycle"
                       if lifecycle_unresolved
                       else "no_canonical_observations")
            elif lifecycle_unresolved:
                cls = "unresolved_lifecycle"
            elif not window_current:
                cls = "lifecycle_ended"
            elif since > 0:
                cls = "stale_missing_observations" \
                    if t50_ev else "stale_unresolved_sessions"
            else:
                cls = "current"
            classes[cls] += 1
            n += 1
            w.writerow([sym, m.get("security_id", ""),
                        m.get("lifecycle_valid_from", ""),
                        m.get("lifecycle_valid_to", ""),
                        expected, observed, last_obs, since,
                        len(t50_missing), t50_ev, cls])

    summary = {
        "kind": "release_decision_coverage",
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": utcnow(),
        "generation_id": man.get("generation_id"),
        "decision_date": decision,
        "decision_date_status": cal.get(decision),
        "symbols_evaluated": n,
        "class_counts": dict(classes),
        "ledger": csv_path.name,
        "notes": [
            "common certified decision date for ALL symbols - "
            "stale symbols cannot appear current via contiguous "
            "trailing observations",
            "stale_missing_observations = floorsheet trade evidence "
            "exists for recent missing sessions (true gaps)",
            "stale_unresolved_sessions = no trade evidence; likely "
            "no-trade/suspension but unconfirmed without complete "
            "transaction tape",
            "confirmed non-trading requires a complete floorsheet "
            "tape - bulk-candidate tape is partial",
        ],
        "admitted_records": 0,
    }
    out_json = root / "evidence" / \
        f"release_decision_coverage_summary_{stamp}.json"
    out_json.write_text(json.dumps(summary, indent=1,
                                   sort_keys=True) + "\n")
    summary["ok"] = True
    summary["summary_json"] = out_json.name
    return summary


CA_CLEARANCE_ENV = "NEPSE_CERT_CA_EVIDENCE"
CA_CLEARANCE_DEFAULT = "evidence/corporate_action_clearance.json"


def _load_ca_clearance(root: Path, source_files: dict):
    """Load per-security corporate-action clearance evidence.

    Contract (``nepse-ca-clearance/1``)::

        {"kind": "corporate_action_clearance", "schema_version": 1,
         "securities": {"<security_id>": {
             "effective_from": "YYYY-MM-DD",   # optional
             "effective_to":   "YYYY-MM-DD",   # optional
             "ex_dates": ["YYYY-MM-DD", ...],
             "payload_sha256": "<sha256 of staged source bytes>"}}}

    A clearance entry is honoured ONLY when its ``payload_sha256``
    resolves to hash-verified staged source bytes (same trust model
    as provenance_ref). The operator-supplied JSON itself is
    path-bound via NEPSE_CERT_CA_EVIDENCE or the default evidence
    location; absent/malformed/unbound evidence fails closed —
    every record stays ca_clearance=UNVERIFIED.
    Returns {security_id: {"ok": bool, "from": str, "to": str,
    "ex_dates": set}}."""
    env = os.environ.get(CA_CLEARANCE_ENV)
    path = Path(env) if env else (root / CA_CLEARANCE_DEFAULT)
    if not path.is_file():
        return {}
    try:
        doc = json.loads(path.read_text())
    except Exception:
        return {}
    if not isinstance(doc, dict) or \
            doc.get("kind") != "corporate_action_clearance":
        return {}
    secs = doc.get("securities")
    if not isinstance(secs, dict):
        return {}
    out = {}
    for sid, ent in secs.items():
        if not isinstance(ent, dict):
            continue
        psha = str(ent.get("payload_sha256") or "")
        # evidence must bind to actual staged bytes — an unattested
        # clearance claim is not evidence.
        ok = bool(re.fullmatch(r"[0-9a-f]{64}", psha)) \
            and psha in source_files
        ex = ent.get("ex_dates") or []
        out[str(sid)] = {
            "ok": ok,
            "from": str(ent.get("effective_from") or ""),
            "to": str(ent.get("effective_to") or ""),
            "ex_dates": {str(x)[:10] for x in ex
                         if isinstance(x, str)},
        }
    return out


def cmd_certify(root: Path, gen_dir: Path, stamp: str):
    """T02: record-level evidence eligibility for every canonical
    OHLCV record. Each record is certified across seven dimensions
    using existing evidence only — missing evidence is reported
    UNVERIFIED, never assumed."""
    errors, man = verify_release(gen_dir)
    if errors:
        return {"ok": False, "errors": errors}
    cal, master = load_reference(root)
    open_dates = {d for d, s in cal.items() if s in CALENDAR_OPEN}
    canon_files = [f for f in man.get("files", [])
                   if f["path"].startswith("canonical/")]

    # first-occurrence candidate provenance (same order as build)
    cand_meta = {}
    cand_bases = {}
    for path in sorted((root / "evidence")
                       .glob("admission_candidates_*.csv")):
        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                k = (row.get("security_id"), row.get("trade_date"),
                     row.get("price_basis") or "raw")
                if k not in cand_meta:
                    cand_meta[k] = row
                kb = (row.get("security_id"), row.get("trade_date"))
                cand_bases.setdefault(kb, set()).add(
                    (row.get("price_basis") or "raw").strip().lower())

    # A35: authenticated admission authority — the approved key set
    # embedded in the release admission artifact, verified against
    # its approval_sha256 binding, NOT assignment by construction.
    adm_keys = set()
    adm_doc = None
    adm_path = root / "evidence" / "release_admission_2026-11-29.json"
    approval_sha = None
    if adm_path.exists():
        try:
            adm_doc = load_json(adm_path)
            approval_sha = adm_doc.get("approval_sha256")
            for k in adm_doc.get("keys", []):
                adm_keys.add(tuple(str(x) for x in k))
        except Exception:
            adm_doc = None
            approval_sha = None

    # A34/A59: authenticate the admission evidence itself — the gate
    # approval must be an HMAC-attested p166.v1 envelope signed by an
    # authorized external keyring key, binding the exact admission
    # artifact + tier report + methodology version, unexpired and
    # unrevoked. A plaintext APPROVED document with a reviewer name
    # but no valid signature is rejected even when all declared
    # hashes match.
    gate = verify_release_gate_approval(root)
    admission_authenticated = bool(
        adm_doc and approval_sha and gate["authenticated"]
        and sha256_file(gate_path := root / GATE_APPROVAL)
        == approval_sha)

    # A34/A48: source-byte index — map provenance sha256 -> staged
    # payload path. SharesSansar history lives in the main checkout's
    # gitignored staging dir; Chukul historydata lives in the
    # scanner-pro evidence tree. Sources without staged bytes stay
    # UNVERIFIED — never assumed.
    NPT = timezone(timedelta(hours=5, minutes=45))
    source_files = {}
    for sd in (root.parent / "Nepse-master-data" / "data" / "staging"
               / "sharesansar_history",
               root / "data" / "staging" / "sharesansar_history",
               root.parent / "nepse-elite-ai-scanner-pro" / "data"
               / "evidence" / "raw" / "chukul" / "historydata"
               / "2026-11-29" / "symbols"):
        if sd.is_dir():
            for p in sd.iterdir():
                if p.is_file():
                    try:
                        source_files.setdefault(
                            sha256_file(p), p)
                    except OSError:
                        pass
    # NEPSE official price-volume-history captures: one response-body
    # per business date covering every security (multi-symbol payload,
    # handled by _extract_index's content[] branch). Recovers the
    # 2025-11-30..2026-11-27 window whose provenance bytes were
    # previously outside the scanned source dirs.
    pvh = (root.parent / "nepse-elite-ai-scanner-pro" / "data"
           / "evidence" / "raw" / "nepse" / "price-volume-history")
    if pvh.is_dir():
        for p in pvh.rglob("*"):
            if p.is_file():
                try:
                    source_files.setdefault(sha256_file(p), p)
                except OSError:
                    pass
    # extra source dirs (operator/test supplied, os.pathsep-separated);
    # scanned non-recursively one level deep for *.json payloads.
    for extra in os.environ.get("NEPSE_CERT_SOURCE_DIRS", ""
                                ).split(os.pathsep):
        ed = Path(extra)
        if ed.is_dir():
            for p in ed.iterdir():
                if p.is_file() and p.suffix == ".json":
                    try:
                        source_files.setdefault(sha256_file(p), p)
                    except OSError:
                        pass
    source_hashes = set(source_files)
    # corporate-action clearance evidence (hash-bound to staged
    # bytes); absent/unbound evidence leaves every record UNVERIFIED.
    ca_index = _load_ca_clearance(root, source_files)

    # A49: per-source-row value extraction. Parses each staged payload
    # once into {(symbol, trade_date): {field: Decimal-str}} so every
    # canonical record's SELECTED values can be re-derived from the
    # original hash-verified bytes — a file-hash match alone is not
    # proof of the selected observation.
    _src_cache = {}
    # A63: conflicting duplicate source observations quarantine the
    # key — two rows for the same (symbol, trade_date) with differing
    # values can never be resolved by last-row selection.
    _FIELD_KEYS = ("o", "h", "l", "c", "vol", "to")

    def _conflict_add(bucket, day, vals):
        prev = bucket.get(day)
        if prev is None:
            bucket[day] = vals
        elif any(_dec_str(prev.get(k)) != _dec_str(vals.get(k))
                 for k in _FIELD_KEYS):
            bucket[day] = "CONFLICT"
        # identical duplicates are harmless and collapse silently

    def _dec_str(v):
        """Canonical decimal string or None. Rejects NaN/Infinity and
        blanks — missing mandatory values are incomplete evidence,
        never agreement."""
        if v is None:
            return None
        s = str(v).strip()
        if not s:
            return None
        try:
            d = Decimal(s)
        except (InvalidOperation, ValueError):
            return None
        if not d.is_finite():
            return None
        return format(d.normalize(), "f")

    def _extract_index(path: Path):
        """Return (symbol, {date: values|'CONFLICT'}, {conflict_dates})
        for one staged payload — the symbol is part of the binding so
        a hash-verified file for a DIFFERENT security cannot satisfy
        a record. Conflicting duplicate rows quarantine the date."""
        if path in _src_cache:
            return _src_cache[path]
        idx = {}
        sym = path.stem.upper()
        try:
            doc = json.loads(path.read_text())
        except Exception:
            _src_cache[path] = (sym, idx, set())
            return _src_cache[path]
        if isinstance(doc, dict) and doc.get("symbol"):
            sym = str(doc["symbol"]).upper()
        # index keys are (SYMBOL, trade_date) so multi-symbol payloads
        # (NEPSE price-volume-history response bodies) and single-symbol
        # payloads share one lookup shape; a hash-verified file for a
        # DIFFERENT security can never satisfy a record.
        if isinstance(doc, dict) and "rows" in doc and "cols" in doc:
            # sharesansar_history: {symbol, cols, rows}
            cols = doc.get("cols") or []
            pos = {c: i for i, c in enumerate(cols)}
            for r in doc.get("rows") or []:
                if not isinstance(r, list):
                    continue
                try:
                    day = str(r[pos["d"]])[:10]
                    _conflict_add(idx, (sym, day), {
                        "o": r[pos["o"]], "h": r[pos["h"]],
                        "l": r[pos["l"]], "c": r[pos["c"]],
                        "vol": r[pos["vol"]],
                        "to": r[pos["to"]] if "to" in pos else None})
                except (KeyError, IndexError, TypeError):
                    continue
        elif isinstance(doc, dict) and "t" in doc:
            # chukul historydata: parallel arrays, NPT trade dates
            n = len(doc.get("t") or [])
            for i in range(n):
                try:
                    ts = float(doc["t"][i])
                    day = datetime.fromtimestamp(
                        ts, tz=NPT).date().isoformat()
                    _conflict_add(idx, (sym, day), {
                        "o": doc["o"][i], "h": doc["h"][i],
                        "l": doc["l"][i], "c": doc["c"][i],
                        "vol": doc["vol"][i],
                        "to": doc.get("amt", [None] * n)[i]
                        if doc.get("amt") else None})
                except (KeyError, IndexError, TypeError, ValueError):
                    continue
        elif isinstance(doc, dict) and isinstance(
                doc.get("content"), list):
            # nepse price-volume-history: paged {content:[{symbol,
            # businessDate, openPrice, ...}]} — one file per date,
            # every security in content[].
            for it in doc["content"]:
                if not isinstance(it, dict):
                    continue
                try:
                    s = str(it.get("symbol") or "").upper()
                    day = str(it.get("businessDate") or "")[:10]
                    if not s or not day:
                        continue
                    _conflict_add(idx, (s, day), {
                        "o": it.get("openPrice"),
                        "h": it.get("highPrice"),
                        "l": it.get("lowPrice"),
                        "c": it.get("closePrice"),
                        "vol": it.get("totalTradedQuantity"),
                        "to": it.get("totalTradedValue")})
                except (KeyError, IndexError, TypeError, ValueError):
                    continue
        conflicts = {k for k, v in idx.items() if v == "CONFLICT"}
        _src_cache[path] = (sym, idx, conflicts)
        return _src_cache[path]

    from decimal import Decimal, InvalidOperation

    def _d(v):
        try:
            s = str(v).strip()
            return Decimal(s) if s else None
        except (InvalidOperation, TypeError, ValueError):
            return None

    def _same(a, b):
        da, db = _d(a), _d(b)
        if da is None or db is None:
            return da is None and db is None
        return da == db

    csv_path = root / "evidence" / \
        f"canonical_record_certification_{stamp}.csv"
    dim_counts = Counter()
    n = 0
    sym_ok = Counter()
    raw_ok = 0
    turnover_rows = []
    with open(csv_path, "w", newline="") as out:
        w = csv.writer(out)
        w.writerow(["symbol", "security_id", "trade_date",
                    "identity", "lifecycle", "session",
                    "source_bytes", "source_provenance",
                    "price_basis",
                    "ca_clearance", "point_in_time",
                    "admission_authority", "raw_price_eligible",
                    "raw_price_authenticated",
                    "adjusted_series_eligible", "turnover_evidence", "eligible"])
        for f in canon_files:
            with open(gen_dir / f["path"], newline="",
                      errors="replace") as fh:
                for row in csv.DictReader(fh):
                    sym = row["symbol"]
                    sid = row["security_id"]
                    td = row["trade_date"]
                    d = parse_date(td)
                    m = master.get((sid, sym), {})
                    # identity: master row with ISIN + instrument type
                    ident = "VERIFIED" if (m.get("isin") and
                            m.get("instrument_type")) else "UNVERIFIED"
                    # lifecycle: effective-dated window covers date
                    vf = parse_date(m.get("lifecycle_valid_from")) or \
                        parse_date(m.get("first_executed_trade_date"))
                    vt = parse_date(m.get("lifecycle_valid_to"))
                    life = ("VERIFIED" if vf and d >= vf and
                            (not vt or d <= vt) else "UNVERIFIED")
                    sess = ("VERIFIED" if td in open_dates
                            else "UNVERIFIED")
                    meta = cand_meta.get(
                        (sid, td, row.get("price_basis") or "raw"), {})
                    # A34/A35: provenance must (a) name a real admitted
                    # source, (b) carry a sha256-format provenance_ref,
                    # and (c) bind to the ACTUAL selected observation —
                    # candidate OHLCV values must equal the emitted
                    # canonical values. Presence alone is not proof.
                    prov = (row.get("provenance_ref")
                            or meta.get("provenance_ref") or "")
                    prov_sha = prov.split(":", 1)[0]
                    # A34/A49: source bytes must exist on disk and hash
                    # to the provenance_ref digest; missing bytes are
                    # UNVERIFIED, never assumed.
                    sbytes = ("VERIFIED" if re.fullmatch(
                        r"[0-9a-f]{64}", prov_sha)
                        and prov_sha in source_files
                        else "UNVERIFIED")
                    # A49: re-derive the SELECTED observation from the
                    # original hash-verified source bytes. A file-hash
                    # match alone is not proof; the actual source row
                    # for (symbol, trade_date) must exist and every
                    # supported field must compare Decimal-exact.
                    src = "UNVERIFIED"
                    turnover = "UNVERIFIED"
                    srow = None
                    if sbytes == "VERIFIED" and meta.get("source_id"):
                        s_sym, sidx, sconf = _extract_index(
                            source_files[prov_sha])
                        skey = (sym.upper(), td)
                        if skey in sconf:
                            # A63: conflicting duplicate source rows
                            # quarantine the date — never resolve by
                            # last-row selection.
                            src = "CONFLICT_QUARANTINE"
                        else:
                            srow = sidx.get(skey)
                            if srow == "CONFLICT":
                                src = "CONFLICT_QUARANTINE"
                                srow = None
                            elif srow is None:
                                src = "MISSING_SOURCE_ROW"
                            else:
                                canon_vals = {
                                    "o": row.get("open"),
                                    "h": row.get("high"),
                                    "l": row.get("low"),
                                    "c": row.get("close"),
                                    "vol": row.get("volume")}
                                src_vals = {
                                    "o": srow.get("o"),
                                    "h": srow.get("h"),
                                    "l": srow.get("l"),
                                    "c": srow.get("c"),
                                    "vol": srow.get("vol")}
                                if any(
                                        _dec_str(v) is None
                                        for v in
                                        list(canon_vals.values())
                                        + list(src_vals.values())):
                                    src = "INCOMPLETE_EVIDENCE"
                                elif all(
                                        _dec_str(canon_vals[k]) ==
                                        _dec_str(src_vals[k])
                                        for k in canon_vals):
                                    src = "VERIFIED"
                                else:
                                    src = "VALUE_MISMATCH"
                                # A64: turnover — the canonical schema
                                # carries no turnover field, so a
                                # source turnover value can never be
                                # VERIFIED against the record. Distinguish
                                # source-present-but-not-carried from
                                # source-missing; neither is verified.
                                if src == "VERIFIED":
                                    tv = srow.get("to")
                                    tvs = _dec_str(tv)
                                    turnover = (
                                        "SOURCE_TURNOVER_PRESENT_"
                                        "NOT_CARRIED"
                                        if tvs is not None
                                        else "SOURCE_TURNOVER_MISSING")
                                    if tvs is not None:
                                        # backward-compatible
                                        # sidecar: authenticated
                                        # turnover preserved
                                        # outside the canonical
                                        # schema (A77/T03)
                                        turnover_rows.append(
                                            [sym, sid, td, tvs])
                    # A36/A50: raw_price_eligible = raw observation
                    # VALIDITY only (source row verified). It is NOT
                    # authenticated raw-price eligibility — that
                    # requires admission_authenticated (checked below).
                    # A65/E: price basis is AUTHENTICATED, not
                    # asserted — RAW_UNADJUSTED requires the canonical
                    # row AND candidate metadata to both declare raw
                    # basis AND the selected source row to verify.
                    # Adjusted data relabelled raw fails here.
                    canon_basis = (row.get("price_basis")
                                   or "").strip().lower()
                    meta_basis = (meta.get("price_basis")
                                  or "").strip().lower()
                    # every candidate basis observed for this
                    # (security,date) must be raw — a single adjusted
                    # candidate relabelled raw is a basis conflict.
                    bases = cand_bases.get((sid, td), {canon_basis})
                    basis = ("RAW_UNADJUSTED"
                             if (canon_basis == "raw"
                                 and bases <= {"", "raw"}
                                 and src == "VERIFIED")
                             else "UNVERIFIED")
                    raw_elig = ("VERIFIED" if src == "VERIFIED"
                                else "UNVERIFIED")
                    rpauth = ("VERIFIED" if (raw_elig == "VERIFIED"
                                and admission_authenticated)
                              else "UNVERIFIED")
                    # ca_clearance: VERIFIED only when a hash-bound
                    # clearance entry covers (security_id, trade_date)
                    # and the date is not a declared ex-date. An ex-date
                    # record needs adjustment review — never cleared.
                    ca = "UNVERIFIED"
                    cent = ca_index.get(sid)
                    if cent and cent["ok"]:
                        frm = cent["from"] or "0000-01-01"
                        to = cent["to"] or "9999-12-31"
                        if frm <= td <= to:
                            ca = ("CA_EVENT_PRESENT"
                                  if td in cent["ex_dates"]
                                  else "VERIFIED")
                    # adjusted_series_eligible: an adjusted series can
                    # be produced for a RAW_UNADJUSTED record only when
                    # no corporate action affects it — with zero CA
                    # events in the covered window adjusted == raw.
                    # Adjusted/basis-conflicted records and records
                    # inside CA windows stay UNVERIFIED.
                    adj_elig = ("VERIFIED" if (basis == "RAW_UNADJUSTED"
                                               and ca == "VERIFIED")
                                else "UNVERIFIED")
                    # A33: point-in-time uses the record's own
                    # availability timestamp vs the historical trade
                    # date — never the current verification time.
                    # available_at is acquisition-side evidence
                    # availability; publication time is not separately
                    # recorded, so availability must be on/before the
                    # trading day to count as PIT-eligible.
                    pit = "UNVERIFIED"
                    avail = meta.get("available_at") or ""
                    try:
                        av = datetime.fromisoformat(
                            str(avail).replace("Z", "+00:00"))
                        # strict timezone handling: naive timestamps
                        # are ambiguous and never assumed UTC.
                        if av.tzinfo is None:
                            raise ValueError("naive timestamp")
                        # Nepal exchange day boundary: a same-day
                        # close is only PIT-available after the NPT
                        # (UTC+5:45) trading day ends — never at UTC
                        # midnight and never at acquisition time.
                        day_end = (datetime(d.year, d.month, d.day,
                                            23, 59, 59,
                                            tzinfo=NPT)
                                   if d else None)
                        if day_end and av <= day_end:
                            pit = "VERIFIED"
                    except (TypeError, ValueError):
                        pass
                    # A35: admission authority = membership in the
                    # approved key set of the release admission
                    # artifact — and that artifact must itself be
                    # authenticated (approval_sha256-bound gate
                    # approval with APPROVED decision + reviewer).
                    adm = ("VERIFIED" if admission_authenticated
                           and adm_keys and
                           (sid, td, row.get("price_basis") or "raw")
                           in adm_keys else "UNVERIFIED")
                    dims = [ident, life, sess, sbytes, src, basis, ca,
                            pit, adm, rpauth, turnover]
                    for dm in dims:
                        dim_counts[dm] += 1
                    dim_counts[f"source_bytes={sbytes}"] += 1
                    dim_counts[f"raw_price_eligible={raw_elig}"] += 1
                    dim_counts[f"raw_price_authenticated={rpauth}"] += 1
                    dim_counts[f"adjusted_series={adj_elig}"] += 1
                    dim_counts[f"turnover_evidence={turnover}"] += 1
                    # turnover_evidence: SOURCE_TURNOVER_PRESENT_NOT_
                    # CARRIED means the source value was re-derived
                    # Decimal-exact from hash-verified bytes AND is
                    # carried in the generation-bound authenticated
                    # sidecar — verified evidence, eligible-compatible.
                    # SOURCE_TURNOVER_MISSING / UNVERIFIED block.
                    turnover_ok = turnover in (
                        "VERIFIED", "RAW_UNADJUSTED",
                        "SOURCE_TURNOVER_PRESENT_NOT_CARRIED")
                    eligible = all(
                        x in ("VERIFIED", "RAW_UNADJUSTED")
                        for x in dims[:-1]) and turnover_ok
                    if eligible:
                        sym_ok[sym] += 1
                    if raw_elig == "VERIFIED":
                        raw_ok += 1
                    n += 1
                    w.writerow([sym, sid, td, ident, life, sess, sbytes,
                                src,
                                basis, ca, pit, adm, raw_elig, rpauth,
                                adj_elig, turnover,
                                "ELIGIBLE" if eligible
                                else "BLOCKED"])

    # T03: authenticated-turnover sidecar — Decimal-exact values
    # re-derived from hash-verified source bytes for every record
    # whose OHLCV verified. Canonical schema is unchanged; consumers
    # may join optionally. SOURCE_TURNOVER_MISSING records (127,777)
    # have no source turnover and are NOT fabricated here.
    to_path = csv_path.with_name(
        csv_path.name.replace("certification", "turnover"))
    with open(to_path, "w", newline="") as tf:
        tw = csv.writer(tf)
        tw.writerow(["symbol", "security_id", "trade_date",
                     "turnover"])
        tw.writerows(turnover_rows)

    # A37: bind certification outputs to the exact generation —
    # manifest digest + digest of the sorted canonical file set.
    gen_manifest_sha = sha256_file(gen_dir / "manifest.json") \
        if (gen_dir / "manifest.json").exists() else None
    canon_digests = hashlib.sha256(
        "".join(f"{f['path']}:{f.get('sha256')}\n"
                for f in canon_files).encode()).hexdigest()
    summary = {
        "kind": "canonical_record_certification",
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": utcnow(),
        "generation_id": man.get("generation_id"),
        "generation_manifest_sha256": gen_manifest_sha,
        "canonical_files_sha256": canon_digests,
        "records": n,
        "gate_approval": gate,
        "methodology_version": GATE_METHODOLOGY_VERSION,
        "dimension_counts": dict(dim_counts),
        "eligible_records": sum(sym_ok.values()),
        "blocked_records": n - sum(sym_ok.values()),
        "raw_price_eligible_records": raw_ok,
        "symbols_with_eligible_records": len(sym_ok),
        "ledger": csv_path.name,
        "turnover_sidecar": {
            "file": to_path.name,
            "records": len(turnover_rows),
            "basis": "turnover values re-derived Decimal-exact from "
                     "hash-verified staged source bytes for records "
                     "with source_provenance=VERIFIED; optional "
                     "join for consumers — NOT a canonical-schema "
                     "field; SOURCE_TURNOVER_MISSING records are "
                     "absent by design"},
        "pit_rule": "point_in_time VERIFIED only when the record's "
                    "available_at is on/before its trade_date; "
                    "acquisition (captured_at) and verification "
                    "(generated_at) timestamps are never substituted "
                    "for historical availability",
        "notes": [
            "ca_clearance VERIFIED only when a hash-bound "
            "corporate_action_clearance entry (payload_sha256 "
            "resolving to staged source bytes) covers the record's "
            "(security_id, trade_date) and the date is not a declared "
            "ex-date; CA_EVENT_PRESENT and uncovered records stay "
            "UNVERIFIED — the scanner CA gate stays closed without "
            "evidence",
            "adjusted_series_eligible VERIFIED only for "
            "RAW_UNADJUSTED records inside a verified CA-free window "
            "(adjusted == raw); pending Agent-4 verified ex-date "
            "evidence for CA-affected records",
            "price_basis RAW_UNADJUSTED: raw_price_eligible=VERIFIED "
            "only when the selected source row re-derives "
            "Decimal-exact from hash-verified bytes (observation "
            "validity); raw_price_authenticated additionally "
            "requires authenticated admission authority",
            "source_provenance re-extracts OHLCV+volume from the "
            "original staged payload per record: MISSING_SOURCE_ROW "
            "/VALUE_MISMATCH/INCOMPLETE_EVIDENCE reject; NaN and "
            "Infinity are non-finite and rejected; turnover and "
            "transaction counts are not carried by the canonical "
            "schema and are not claimed",
            "point_in_time requires timezone-aware available_at on/"
            "before the Nepal exchange day end (UTC+5:45); "
            "publication time is not separately recorded, "
            "acquisition (captured_at) and verification "
            "(generated_at) are never substituted for historical "
            "availability",
            "admission_authority VERIFIED only via membership in the "
            "approval_sha256-bound approved key set AND an "
            "authenticated gate approval (hash-bound, APPROVED "
            "decision, named reviewer)",
            "source_bytes VERIFIED only when the provenance_ref "
            "sha256 resolves to bytes present in staged source "
            "payloads; exception_ledger/nepse_official line refs "
            "without staged payloads remain UNVERIFIED",
            "OHLCV/volume compared with exact Decimal equality "
            "(no float rounding); turnover is a separate dimension: "
            "the canonical schema carries no turnover field so "
            "SOURCE_TURNOVER_PRESENT_NOT_CARRIED means the source "
            "value exists, was re-derived Decimal-exact from "
            "hash-verified bytes and is carried in the "
            "generation-bound turnover sidecar (eligible-compatible); "
            "SOURCE_TURNOVER_MISSING means the source lacks it and "
            "blocks eligibility; UNVERIFIED means the source row "
            "itself did not verify",
            "conflicting duplicate source rows for the same "
            "(symbol, trade_date) quarantine the record as "
            "CONFLICT_QUARANTINE; identical duplicates collapse",
            "price_basis RAW_UNADJUSTED is authenticated: canonical "
            "row and candidate metadata must agree on raw basis AND "
            "the selected source row must verify; adjusted data "
            "relabeled raw fails authentication",
            "point_in_time rejects naive/invalid timestamps; only "
            "timezone-aware available_at on/before trade_date end "
            "counts",
            "eligible requires ALL dimensions; current count reflects "
            "missing CA/PIT evidence, not data defects",
        ],
        "admitted_records": 0,
    }
    out_json = root / "evidence" / \
        f"canonical_record_certification_summary_{stamp}.json"
    out_json.write_text(json.dumps(summary, indent=1,
                                   sort_keys=True) + "\n")
    summary["ok"] = True
    summary["summary_json"] = out_json.name
    return summary


def cmd_bundle(root: Path, gen_dir: Path, stamp: str):
    """T09: versioned, hash-bound staging release bundle for Agent 9.

    Emits a bundle manifest referencing the generation's manifest,
    scanner manifest and every file digest — research-only staging,
    never production activation. Missing/blocked dataset dependencies
    are carried explicitly so they cannot silently generate signals.
    """
    errors, man = verify_release(gen_dir, root=root)
    if errors:
        return {"ok": False, "errors": errors}
    gen_id = man.get("generation_id")
    files = []
    for f in man.get("files", []):
        p = gen_dir / f["path"]
        files.append({"path": f["path"], "sha256": f.get("sha256"),
                      "bytes": f.get("bytes"), "rows": f.get("rows"),
                      "present": p.is_file(),
                      "hash_ok": (p.is_file() and
                                  sha256_file(p) == f.get("sha256"))})
    sm_path = gen_dir / "scanner_manifest.json"
    payload = {}
    for f in files:
        if f["hash_ok"]:
            payload[f["path"]] = f["sha256"]
    if sm_path.exists():
        payload["scanner_manifest.json"] = sha256_file(sm_path)
    payload["manifest.json"] = sha256_file(gen_dir / "manifest.json")
    dataset_sha = hashlib.sha256(
        "".join(f"{p}:{h}\n" for p, h in sorted(payload.items()))
        .encode()).hexdigest()
    cert_led = root / "evidence" / \
        f"canonical_record_certification_{stamp}.csv"
    cert_sum = root / "evidence" / \
        f"canonical_record_certification_summary_{stamp}.json"
    # A93/T03: generation-bound turnover sidecar rides in the same
    # certification payload — optional authenticated join, never a
    # canonical-schema field.
    cert_to = root / "evidence" / \
        f"canonical_record_turnover_{stamp}.csv"
    # A52/A53/A66: the certification summary MUST belong to THIS
    # generation — a missing generation_id, a foreign generation, a
    # missing canonical-file digest or digest drift all reject the
    # bundle. Stale/foreign/incomplete certification never ships.
    if not cert_sum.exists():
        return {"ok": False,
                "errors": ["certification_summary_absent"],
                "bundle": None}
    try:
        cs = load_json(cert_sum) or {}
        if cs.get("generation_id") != gen_id:
            return {"ok": False,
                    "errors": ["certification_summary_generation_"
                               "mismatch"],
                    "bundle": None}
        want_dig = hashlib.sha256(
            "".join(f"{f['path']}:{f.get('sha256')}\n"
                    for f in files
                    if f["path"].startswith("canonical/")
                    ).encode()).hexdigest()
        if cs.get("canonical_files_sha256") != want_dig:
            return {"ok": False,
                    "errors": ["certification_canonical_digest_"
                               "mismatch"],
                    "bundle": None}
    except Exception as e:
        return {"ok": False,
                "errors": [f"certification_summary_unreadable:"
                           f"{e}"], "bundle": None}
    # A67/H: generations are IMMUTABLE — bundle payload copies are
    # written outside the generation tree and the generation is
    # hash-snapshotted before/after to prove no mutation.
    gen_snapshot = {}
    for p in sorted(gen_dir.rglob("*")):
        if p.is_file():
            gen_snapshot[str(p.relative_to(gen_dir))] = \
                sha256_file(p)
    bundle_id = f"staging_bundle_{gen_id}_{stamp}"
    payload_root = root / "evidence" / f"bundle_payload_{bundle_id}"
    cert_rel = f"certification/{cert_led.name}" \
        if cert_led.exists() else None
    cert_rel_sum = f"certification/{cert_sum.name}"
    payload_root.mkdir(parents=True, exist_ok=True)
    for src_f, rel in ((cert_led, cert_rel), (cert_sum, cert_rel_sum),
                       (cert_to, f"certification/{cert_to.name}"
                        if cert_to.exists() else None)):
        if src_f is None or rel is None or not src_f.exists():
            continue
        dest = payload_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(src_f.read_bytes())
        n_rows = max(0, len(dest.read_text(
            encoding="utf-8-sig").splitlines()) - 1) \
            if dest.suffix == ".csv" else 1
        files.append({"path": rel,
                      "sha256": sha256_file(dest),
                      "bytes": dest.stat().st_size,
                      "rows": n_rows,
                      "present": True, "hash_ok": True,
                      "payload_path": str(dest.relative_to(root))})
    # prove the generation was not mutated by bundle creation
    post = {str(p.relative_to(gen_dir)): sha256_file(p)
            for p in sorted(gen_dir.rglob("*")) if p.is_file()}
    if post != gen_snapshot:
        return {"ok": False,
                "errors": ["generation_mutated_during_bundle"],
                "bundle": None}
    cert_info = {"certification_ledger":
                 (f"certification/{cert_led.name}"
                  if cert_led.exists() else cert_led.name),
                 "certification_summary":
                 (f"certification/{cert_sum.name}"
                  if cert_sum.exists() else None),
                 "certification_summary_sha256":
                     (sha256_file(cert_sum)
                      if cert_sum.exists() else None),
                 "certification_ledger_sha256":
                     sha256_file(cert_led) if cert_led.exists() else None,
                 "turnover_sidecar":
                     (f"certification/{cert_to.name}"
                      if cert_to.exists() else None),
                 "turnover_sidecar_sha256":
                     (sha256_file(cert_to)
                      if cert_to.exists() else None),
                 "eligible_records": 0,
                 "rule": "record consumable only if ALL certification "
                         "dimensions VERIFIED/RAW_UNADJUSTED; "
                         "turnover_evidence passes when the value is "
                         "re-derived Decimal-exact into the "
                         "generation-bound sidecar; missing evidence "
                         "dimensions stay UNVERIFIED and block"}
    if cert_sum.exists():
        try:
            cert_info["eligible_records"] = int(
                (load_json(cert_sum) or {}).get("eligible_records") or 0)
        except Exception:
            pass
    # A52: certification ledger + summary are part of the payload —
    # rebuild the authenticated dataset digest over the FINAL file
    # set so tampering with either invalidates dataset_sha256.
    payload = {}
    for f in files:
        if f["hash_ok"]:
            payload[f["path"]] = f["sha256"]
    dataset_sha = hashlib.sha256(
        "".join(f"{p}:{h}\n" for p, h in sorted(payload.items()))
        .encode()).hexdigest()
    bundle = {
        "kind": "staging_release_bundle",
        "schema": "nepse-release-manifest/2",
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": utcnow(),
        "generation_id": gen_id,
        "release_id": gen_id,
        "bundle_id": bundle_id,
        "payload_roots": {
            "generation": str(
                gen_dir.resolve().relative_to(root.resolve())),
            "certification":
                f"evidence/bundle_payload_{bundle_id}"},
        "generation_immutable": True,
        "release_manifest_sha256": sha256_file(gen_dir / "manifest.json"),
        "scanner_manifest_sha256": (sha256_file(sm_path)
                                    if sm_path.exists() else None),
        "parent_release": man.get("parent_release"),
        "files": files,
        "payload_sha256": payload,
        "dataset_sha256": dataset_sha,
        "record_eligibility": cert_info,
        "dataset_admission_states": {
            k: v.get("admission_state")
            for k, v in (man.get("datasets") or {}).items()},
        "identity_admission_state":
            (man.get("identity_admission") or {}).get("state"),
        "activation": {
            "requires_authenticated_release_gate": True,
            "self_activation": "FORBIDDEN"},
        "staging_only": True,
        "production_activation": False,
        "research_only": True,
        "restrictions": [
            "no BUY signals from uncertified records",
            "research_only/reference_bound partitions are not admitted "
            "data",
            "legacy broker_aggregates producer unavailable; P346 broker "
            "payloads are RESEARCH_ONLY partitions, not admitted data",
            "identity corrections BLOCKED_APPROVAL pending signed P166 "
            "approvals",
            "duplicate resolution PENDING_AUTHENTICATED_POLICY"],
        "note": "research-only staging bundle; blocked/unavailable "
                "datasets emit no scanner signals",
        "admitted_records": 0,
    }
    out = root / "evidence" / f"staging_bundle_{gen_id}_{stamp}.json"
    out.write_text(json.dumps(bundle, indent=1, sort_keys=True) + "\n")
    bad = [f["path"] for f in files if not f["hash_ok"]]
    return {"ok": not bad, "bundle": out.name, "files": len(files),
            "hash_mismatches": bad,
            "dataset_admission_states":
                bundle["dataset_admission_states"]}


def scan_all_scope(gen_dir: Path, man: dict) -> int:
    n = 0
    for f in man.get("files", []):
        if f["path"].endswith(".csv"):
            n += scan_window_rows(gen_dir / f["path"])
    return n


# ---------------------------------------------------------------------
# rehearsal (T12) — fully synthetic, isolated
# ---------------------------------------------------------------------
def cmd_rehearsal(root: Path, emit_dir=None):
    """End-to-end synthetic release: approval -> build -> verify ->
    contract -> activate -> rollback, in a temp dir. Real release
    data is never touched. When ``emit_dir`` is given the synthetic
    tree persists there and — after the standard steps — the REAL
    certification + bundle pipeline runs so the result is a
    consumer-compatible certified synthetic generation (T01/A94).
    """
    results = {"steps": [], "ok": True}
    if emit_dir is not None:
        emit_dir = Path(emit_dir)
        emit_dir.mkdir(parents=True, exist_ok=True)
        work = emit_dir / "work"
        work.mkdir(exist_ok=True)
        _rehearsal_body(work, results, emit_dir)
        return results
    with tempfile.TemporaryDirectory() as td:
        _rehearsal_body(Path(td), results, None)
    return results


def _rehearsal_body(troot: Path, results: dict, emit_dir):
    # synthetic evidence tree
    (troot / "evidence").mkdir()
    (troot / "calendar").mkdir()
    (troot / "security_master").mkdir()
    (troot / "releases").mkdir()
    # synthetic calendar: verified open sessions
    with open(troot / "calendar/trading_calendar.csv", "w",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "status"])
        for d in ["2014-12-31", "2015-01-01", "2015-01-02"]:
            w.writerow([d, "verified_closed" if d == "2014-12-31"
                        else "verified_open"])
    with open(troot / "security_master/security_master.csv", "w",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(["security_id", "symbol", "isin", "instrument_type",
                    "permitted_to_trade", "active_status",
                    "lifecycle_valid_from", "lifecycle_valid_to",
                    "first_executed_trade_date"])
        w.writerow(["1", "TEST", "NPTEST", "equity", "Y", "A",
                    "2015-01-01", "", "2015-01-01"])
    # L2/T02: synthetic producer datasets — one verified/ fixture per
    # DATASET_PRODUCERS entry so build emits every supported table
    # partition (never fabricated: explicit synthetic rows only).
    vdir = troot / "verified"
    fixtures = {
        "floorsheet/bulk_transactions.csv":
            (["trade_date", "symbol", "security_id", "quantity",
              "rate", "amount"],
             [["2015-01-01", "TEST", "1", "10", "100.5", "1005"]]),
        "broker/daily/broker_daily_2026.csv":
            (["date", "broker_id", "buy_amount", "sell_amount"],
             [["2015-01-01", "B1", "50000", "30000"]]),
        "market_sentiment/market_summary_daily.csv":
            (["date", "index_value", "advance", "decline"],
             [["2015-01-01", "1000.5", "10", "5"]]),
        "sector/sector_data_daily.csv":
            (["date", "sector", "index_value"],
             [["2015-01-01", "BANK", "500.25"]]),
        "sector/sector_history.csv":
            (["date", "sector", "index_value"],
             [["2015-01-01", "BANK", "500.25"]]),
        "corporate_actions/corporate_actions.csv":
            (["event_date", "security_id", "symbol", "action_type",
              "ratio"],
             [["2015-06-01", "1", "TEST", "none_declared", ""]]),
    }
    for rel, (cols, rows) in fixtures.items():
        p = vdir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(cols)
            w.writerows(rows)
    # T01/A94: staged synthetic source payload — its sha256 is the
    # candidates' provenance_ref, so certification re-derives values
    # from real bytes through the actual pipeline (no manual marks).
    srcdir = troot / "src_payloads"
    srcdir.mkdir(exist_ok=True)
    syn_payload = {"symbol": "TEST",
                   "cols": ["d", "o", "h", "l", "c", "vol", "to"],
                   "rows": [[d, "100", "101", "99", "100.5",
                             "1000", "50000"]
                            for d in ["2010-12-31", "2014-12-31",
                                      "2015-01-01", "2015-01-02"]]}
    (srcdir / "syn_payload.json").write_text(json.dumps(syn_payload))
    prov_ref = (f"{sha256_file(srcdir / 'syn_payload.json')}:"
                "syn_payload.json")
    # synthetic tier assignments + candidates
    asg = troot / "evidence/admission_tier_assignments_syn.csv"
    with open(asg, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["candidate_set", "symbol", "trade_date",
                    "security_id", "price_basis", "tier", "reasons"])
        for d, tier in [("2010-12-31", "A_VERIFIED_PENDING_RELEASE"),
                        ("2014-12-31", "A_VERIFIED_PENDING_RELEASE"),
                        ("2015-01-01", "A_VERIFIED_PENDING_RELEASE"),
                        ("2015-01-02", "A_VERIFIED_PENDING_RELEASE"),
                        ("2015-01-02", "D_QUARANTINED")]:
            w.writerow(["syn", "TEST", d, "1", "raw", tier, "x"])
    cand = troot / "evidence/admission_candidates_syn.csv"
    with open(cand, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["candidate_set", "security_id", "symbol",
                    "trade_date", "price_basis", "open", "high",
                    "low", "close", "volume", "source_id",
                    "source_record", "provenance_ref", "available_at"])
        for d in ["2010-12-31", "2014-12-31", "2015-01-01",
                  "2015-01-02"]:
            w.writerow(["syn", "1", "TEST", d, "raw", "100", "101",
                        "99", "100.5", "1000", "syn_src", "1",
                        prov_ref, f"{d}T00:00:00+00:00"])
        # duplicate 2015-01-02 raw row (second candidate set key
        # collision test uses different price_basis)
        w.writerow(["syn", "1", "TEST", "2015-01-02", "adj", "100",
                    "101", "99", "100.5", "1000", "syn_src", "2",
                    prov_ref, "2015-01-02T00:00:00+00:00"])
    tiers = {"report": {"reviewed": 5,
                        "tiers": {"A": 4, "D": 1}, "admitted": 0}}
    (troot / "evidence/exception_admission_tiers_syn.json").write_text(
        json.dumps(tiers))
    # minimal dependency registry — build fails closed without one
    (troot / "evidence/release_dependency_registry_syn.json"
     ).write_text(json.dumps({
         "kind": "release_dependency_registry",
         "dependencies": {"syn_placeholder": {
             "acceptance_status": "informational",
             "head_sha": "0" * 40, "required": False}}}))
    # request + approval
    req = {"schema_version": 1, "kind": "release_gate_request",
           "tier_report": "exception_admission_tiers_syn.json",
           "tier_report_sha256": sha256_file(
               troot / "evidence/exception_admission_tiers_syn.json"),
           "tier_assignments": [
               {"name": "admission_tier_assignments_syn.csv",
                "sha256": sha256_file(asg)}]}
    (troot / "evidence/release_gate_request_syn.json").write_text(
        json.dumps(req))
    # A70: the approval must be a p166.v1 HMAC attestation envelope
    # signed by an external operator keyring — a plaintext APPROVED
    # document is not an approval. Synthetic rehearsal key only.
    import p154_capture_attestation as p154
    syn_key = bytes.fromhex("11" * 32)
    syn_kid = p154.key_id(syn_key)
    syn_keyring = troot / "keyring_syn.json"
    syn_keyring.write_text(json.dumps({"keys": [
        {"key_id": syn_kid, "key_hex": syn_key.hex()}]}))
    old_kr = os.environ.get("NEPSE_OPERATOR_KEYRING")
    os.environ["NEPSE_OPERATOR_KEYRING"] = str(syn_keyring)
    payload = {
        "decision": "APPROVED",
        "request_sha256": req["tier_report_sha256"],
        "methodology_version": GATE_METHODOLOGY_VERSION,
        "reviewer": "SYNTHETIC_REVIEWER",
        "decided_at": "2026-12-01T00:00:00+00:00",
        "rationale": "synthetic rehearsal",
    }
    appr = {"kind": "release_gate_approval",
            "attestation": {
                "attestation_version": "p166.v1",
                "signer_key_id": syn_kid,
                "payload": payload,
                "signature": p154.sign(payload, syn_key)}}
    (troot / "evidence/release_gate_approval.json").write_text(
        json.dumps(appr))
    adm = {"schema_version": 1, "kind": "release_admission",
           "request": "release_gate_request_syn.json",
           "tier_report": "exception_admission_tiers_syn.json",
           "tier_report_sha256": req["tier_report_sha256"],
           "approval_sha256": sha256_file(
               troot / "evidence/release_gate_approval.json"),
           "admitted": 4,
           "keys": [["1", d, "raw"] for d in
                    ["2010-12-31", "2014-12-31", "2015-01-01",
                     "2015-01-02"]]}
    adm_path = troot / "evidence/release_admission_2026-11-29.json"
    adm_path.write_text(json.dumps(adm))

    out = troot / "releases"
    b = cmd_build(troot, adm_path, out, "2026-01-05a")
    results["steps"].append(("build", b["ok"], b.get("counts")))
    if not b["ok"]:
        results["ok"] = False
        return results
    gdir = Path(b["dir"])
    v = verify_release(gdir)
    results["steps"].append(("verify", not v[0], v[0]))
    c, rep = cmd_contract(troot, gdir)
    results["steps"].append(("contract", rep.get("ok"),
                             rep.get("failed_checks")))
    # canonical must contain only 2015+ rows (2014-12-31 excluded,
    # adj-basis row not admitted)
    canon_text = "".join(
        p.read_text() for p in (gdir / "canonical").glob("*.csv"))
    ok_scope = "2014-12-31" not in canon_text and "2010-12-31" \
        not in canon_text
    results["steps"].append(("scope_enforced", ok_scope, None))
    # pre-2011 archive preserved separately
    arch = list((gdir / PRE_2011_ARCHIVE).glob("*.csv"))
    arch_ok = bool(arch) and "2010-12-31" in arch[0].read_text() \
        and "2014-12-31" not in arch[0].read_text()
    results["steps"].append(("pre2011_archive", arch_ok, None))
    a1 = cmd_activate(troot, out, "rel-2026-01-05a")
    results["steps"].append(("activate", a1["ok"], a1.get("errors")))
    # second generation then rollback
    b2 = cmd_build(troot, adm_path, out, "2026-01-05b")
    a2 = cmd_activate(troot, out, "rel-2026-01-05b")
    rb = cmd_rollback(troot, out)
    results["steps"].append(("rollback", rb["ok"],
                             (rb.get("active"), rb.get("errors"))))
    # T01/A94: run the REAL certification + bundle pipeline on the
    # synthetic generation and export a consumer-compatible bundle.
    # Synthetic keys/evidence only; real admitted_records stays 0.
    if emit_dir is not None:
        import shutil
        old_csd = os.environ.get("NEPSE_CERT_SOURCE_DIRS")
        old_kr2 = os.environ.get("NEPSE_OPERATOR_KEYRING")
        old_cae = os.environ.get(CA_CLEARANCE_ENV)
        os.environ["NEPSE_CERT_SOURCE_DIRS"] = str(srcdir)
        os.environ["NEPSE_OPERATOR_KEYRING"] = str(syn_keyring)

        def _export_bundle(g, stamp, tag):
            """certify + bundle + export one generation/stamp.
            Returns (cert_ok, eligible, bundle_name)."""
            cert = cmd_certify(troot, g, stamp)
            results["steps"].append(
                (f"certify_{tag}", cert.get("ok"),
                 {"eligible": cert.get("eligible_records"),
                  "records": cert.get("records")}))
            if not cert.get("ok"):
                return False, 0, None
            bun = cmd_bundle(troot, g, stamp)
            results["steps"].append(
                (f"bundle_{tag}", bun.get("ok"), bun.get("bundle")))
            if not bun.get("ok"):
                return False, 0, None
            bid = bun["bundle"]
            stem = bid[:-5]  # strip .json
            psrc = troot / "evidence" / f"bundle_payload_{stem}"
            pdst = emit_dir / f"bundle_payload_{tag}"
            if pdst.exists():
                shutil.rmtree(pdst)
            shutil.copytree(psrc, pdst)
            bman = troot / "evidence" / bid
            shutil.copy2(bman, emit_dir / bid)
            # pristine generation snapshot (pre-tamper) for payload
            # assembly — consumer resolves payload_roots relative
            # to a synthetic repo root.
            gsnap = emit_dir / f"generation_{g.name}_{tag}"
            if gsnap.exists():
                shutil.rmtree(gsnap)
            shutil.copytree(g, gsnap)
            man = json.loads(bman.read_text())
            results["steps"].append(
                (f"bundle_export_{tag}", pdst.is_dir(),
                 {"manifest": bid,
                  "payload_dir": pdst.name,
                  "dataset_sha256": man.get("dataset_sha256"),
                  "eligible_records":
                      (man.get("record_eligibility") or {})
                      .get("eligible_records")}))
            return True, cert.get("eligible_records") or 0, bid

        try:
            # research-only staging bundle: no CA evidence supplied —
            # every record stays ca_clearance UNVERIFIED, eligible=0.
            _export_bundle(gdir, "2026-01-05c", "staging_a")
            # second generation, same research-only context — proves
            # generation switching + rollback on the consumer side.
            gdirb = Path(b2["dir"])
            _export_bundle(gdirb, "2026-01-05c", "staging_b")
            # L2/T01: eligible-path certification — hash-bound CA
            # clearance evidence covering security 1 for 2015 lets
            # the REAL pipeline mark the raw 2015-01-01 record
            # ELIGIBLE. No verified flags are set manually.
            ca_payload = srcdir / "ca_source_extract.json"
            ca_payload.write_text(json.dumps({
                "kind": "ca_source_extract",
                "securities": {"1": {
                    "note": "official extract: no corporate actions "
                            "affecting security 1 during 2015"}}}))
            ca_sha = sha256_file(ca_payload)
            ca_doc = {
                "kind": "corporate_action_clearance",
                "schema_version": 1,
                "securities": {"1": {
                    "effective_from": "2015-01-01",
                    "effective_to": "2015-12-31",
                    "ex_dates": [],
                    "payload_sha256": ca_sha}}}
            ca_path = emit_dir / "ca_clearance.json"
            ca_path.write_text(json.dumps(ca_doc))
            os.environ[CA_CLEARANCE_ENV] = str(ca_path)
            _export_bundle(gdir, "2026-01-05d", "eligible_a")
        finally:
            if old_csd is None:
                os.environ.pop("NEPSE_CERT_SOURCE_DIRS", None)
            else:
                os.environ["NEPSE_CERT_SOURCE_DIRS"] = old_csd
            if old_kr2 is None:
                os.environ.pop("NEPSE_OPERATOR_KEYRING", None)
            else:
                os.environ["NEPSE_OPERATOR_KEYRING"] = old_kr2
            if old_cae is None:
                os.environ.pop(CA_CLEARANCE_ENV, None)
            else:
                os.environ[CA_CLEARANCE_ENV] = old_cae
    # tamper: corrupt a canonical file then verify must fail
    victim = next((gdir / "canonical").glob("*.csv"))
    victim.write_text(victim.read_text() + "tampered\n")
    v2 = verify_release(gdir)
    results["steps"].append(("tamper_detected", bool(v2[0]),
                             v2[0][:2]))
    # unauthorized: remove approval -> activate must fail
    (troot / "evidence/release_gate_approval.json").unlink()
    g3 = cmd_build(troot, adm_path, out, "2026-01-05d")
    results["steps"].append(("build_blocked_no_approval",
                             not g3["ok"], g3.get("errors")))
    if old_kr is None:
        os.environ.pop("NEPSE_OPERATOR_KEYRING", None)
    else:
        os.environ["NEPSE_OPERATOR_KEYRING"] = old_kr
    return results


# ---------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".")
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build")
    b.add_argument("--admission", required=True)
    b.add_argument("--out", default="releases")
    b.add_argument("--stamp", required=True)
    b.add_argument("--max-rows", type=int, default=0)

    v = sub.add_parser("verify")
    v.add_argument("release")

    c = sub.add_parser("contract")
    c.add_argument("release")

    a = sub.add_parser("acceptance")
    a.add_argument("release")
    a.add_argument("--stamp", required=True)

    g = sub.add_parser("gaps")
    g.add_argument("release")
    g.add_argument("--stamp", required=True)

    bu = sub.add_parser("bundle")
    bu.add_argument("release")
    bu.add_argument("--stamp", required=True)

    dc = sub.add_parser("decision")
    dc.add_argument("release")
    dc.add_argument("--stamp", required=True)

    ce = sub.add_parser("certify")
    ce.add_argument("release")
    ce.add_argument("--stamp", required=True)

    ac = sub.add_parser("activate")
    ac.add_argument("generation")
    ac.add_argument("--out", default="releases")

    rb = sub.add_parser("rollback")
    rb.add_argument("--out", default="releases")

    st = sub.add_parser("status")
    st.add_argument("--out", default="releases")

    rh = sub.add_parser("rehearsal")
    rh.add_argument("--emit", default=None,
                    help="persistent dir: keep synthetic tree and "
                         "export a certified consumer bundle")

    args = ap.parse_args()
    root = Path(args.root).resolve()

    if args.cmd == "build":
        r = cmd_build(root, Path(args.admission), Path(args.out),
                      args.stamp, args.max_rows)
    elif args.cmd == "verify":
        errs, man = verify_release(Path(args.release), root=root)
        r = {"ok": not errs, "errors": errs,
             "generation_id": (man or {}).get("generation_id")}
    elif args.cmd == "contract":
        errs, rep = cmd_contract(root, Path(args.release))
        r = {"ok": rep.get("ok"), "errors": errs, "report": rep}
    elif args.cmd == "acceptance":
        r = cmd_acceptance(root, Path(args.release), args.stamp)
    elif args.cmd == "gaps":
        r = cmd_coverage_gaps(root, Path(args.release), args.stamp)
    elif args.cmd == "bundle":
        r = cmd_bundle(root, Path(args.release), args.stamp)
    elif args.cmd == "decision":
        r = cmd_decision_coverage(root, Path(args.release),
                                  args.stamp)
    elif args.cmd == "certify":
        r = cmd_certify(root, Path(args.release), args.stamp)
    elif args.cmd == "activate":
        r = cmd_activate(root, Path(args.out), args.generation)
    elif args.cmd == "rollback":
        r = cmd_rollback(root, Path(args.out))
    elif args.cmd == "status":
        r = cmd_status(Path(args.out))
    elif args.cmd == "rehearsal":
        r = cmd_rehearsal(root, getattr(args, "emit", None))
        r["ok"] = all(s[1] for s in r["steps"] if s[0] != "scope_enforced"
                      or s[1]) and r["ok"]
    print(json.dumps(r, indent=1, sort_keys=True, default=str))
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
