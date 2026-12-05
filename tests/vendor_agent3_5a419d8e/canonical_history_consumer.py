"""Certified-history consumer for Agent-8 release bundles (T04).

Fail-closed gate between a ``staging_release_bundle`` envelope
(``nepse-release-manifest/1|2``) and the backtesting engine. A bundle
is consumable ONLY when every check passes:

- schema/kind recognised, ``staging_only`` and ``research_only`` true,
  ``production_activation`` false;
- ``dataset_sha256`` recomputes over the sorted ``path:sha256`` map;
- every ``payload_sha256`` entry verifies against staged bytes;
- certification summary reports ``gate_approval.authenticated`` true;
- ``record_eligibility.eligible_records`` > 0;
- per-record certification ledger marks a row ``eligible == "ELIGIBLE"``
  (every other value, including missing/unknown tokens, is refused);
- row ``available_at`` is timezone-aware and <= ``decision_cutoff``
  (point-in-time: no future information).

Current Agent-8 bundles report ``eligible_records: 0`` and
``gate_approval.authenticated: false`` — this consumer therefore
returns BLOCKED today. That is the correct, honest state; nothing
here fabricates eligibility.
"""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

_ACCEPTED_SCHEMAS = {"nepse-release-manifest/1", "nepse-release-manifest/2"}
_REQUIRED_TOP = ("schema", "schema_version", "bundle_id", "kind",
                 "staging_only", "production_activation", "research_only",
                 "dataset_sha256", "payload_sha256", "payload_roots",
                 "record_eligibility", "files")
_OHLCV_COLUMNS = ("symbol", "session_date", "open", "high", "low",
                  "close", "volume", "available_at")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _dataset_digest(payload_sha256: Mapping[str, str]) -> str:
    lines = "".join(f"{p}:{payload_sha256[p]}\n"
                    for p in sorted(payload_sha256))
    return hashlib.sha256(lines.encode()).hexdigest()


def _resolve_payload_root(bundle_dir: Path, rel: str,
                          payload_roots: Mapping[str, str],
                          repo_root: Path) -> Path | None:
    """Locate a payload-relative path. ``payload_roots`` values are
    repo-root-relative; ``rel`` may itself be root-relative."""
    for root in payload_roots.values():
        cand = repo_root / str(root) / rel
        if cand.is_file():
            return cand
    for cand in (repo_root / rel, bundle_dir / rel):
        if cand.is_file():
            return cand
    return None


def inspect_release_bundle(bundle_json: str | Path,
                           repo_root: str | Path | None = None
                           ) -> dict[str, Any]:
    """Verify a release-bundle envelope. Returns a verdict dict; never
    raises for malformed input — every defect becomes a reason."""
    bundle_dir = Path(bundle_json).resolve().parent
    root = Path(repo_root).resolve() if repo_root else bundle_dir.parent
    reasons: list[str] = []
    try:
        env = json.loads(Path(bundle_json).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return {"status": "BLOCKED", "reasons": [f"bundle_unreadable:{exc}"],
                "admission_allowed": False}
    if not isinstance(env, dict):
        return {"status": "BLOCKED", "reasons": ["bundle_not_object"],
                "admission_allowed": False}
    for k in _REQUIRED_TOP:
        if k not in env:
            reasons.append(f"missing_field:{k}")
    if env.get("schema") not in _ACCEPTED_SCHEMAS:
        reasons.append("unsupported_schema")
    if env.get("kind") != "staging_release_bundle":
        reasons.append("unexpected_kind")
    if env.get("staging_only") is not True:
        reasons.append("not_staging_only")
    if env.get("production_activation") is not False:
        reasons.append("production_activation_flagged")
    if env.get("research_only") is not True:
        reasons.append("not_research_only")

    payload_sha256 = env.get("payload_sha256") or {}
    payload_roots = env.get("payload_roots") or {}
    if isinstance(payload_sha256, dict) and payload_sha256:
        recomputed = _dataset_digest(
            {str(k): str(v) for k, v in payload_sha256.items()})
        if recomputed != env.get("dataset_sha256"):
            reasons.append("dataset_sha256_mismatch")
        verified_files = 0
        for rel, expect in payload_sha256.items():
            f = _resolve_payload_root(bundle_dir, str(rel), payload_roots, root)
            if f is None:
                # payloads may live under repo_root-relative roots
                f = root / str(rel)
            if f is None or not f.is_file():
                reasons.append(f"payload_missing:{rel}")
                continue
            actual = _sha256_file(f)
            if actual != str(expect).lower():
                reasons.append(f"payload_sha256_mismatch:{rel}")
            else:
                verified_files += 1
    else:
        reasons.append("payload_sha256_empty")
        verified_files = 0

    elig = env.get("record_eligibility") or {}
    eligible_records = elig.get("eligible_records")
    if not isinstance(eligible_records, int) or eligible_records <= 0:
        reasons.append("no_eligible_records")

    # certification summary must attest an authenticated gate approval
    summary_rel = elig.get("certification_summary")
    summary_sha = elig.get("certification_summary_sha256")
    gate_authenticated = False
    if summary_rel:
        sf = _resolve_payload_root(bundle_dir, str(summary_rel),
                                   payload_roots, root)
        if sf is not None and sf.is_file():
            if summary_sha and _sha256_file(sf) != str(summary_sha):
                reasons.append("certification_summary_sha256_mismatch")
            else:
                try:
                    summ = json.loads(sf.read_text())
                    gate = (summ.get("gate_approval") or {})
                    gate_authenticated = gate.get("authenticated") is True
                except (OSError, json.JSONDecodeError):
                    reasons.append("certification_summary_unreadable")
        else:
            reasons.append("certification_summary_missing")
    else:
        reasons.append("certification_summary_unreferenced")
    if not gate_authenticated:
        reasons.append("gate_approval_not_authenticated")

    admitted = not reasons
    return {
        "status": "ADMITTED_FOR_RESEARCH" if admitted else "BLOCKED",
        "admission_allowed": admitted,
        "production_promotion_allowed": False,
        "bundle_id": env.get("bundle_id"),
        "release_id": env.get("release_id"),
        "eligible_records": eligible_records,
        "verified_payload_files": verified_files,
        "gate_approval_authenticated": gate_authenticated,
        "reasons": reasons,
        "policy": ("release_bundle_fail_closed_no_self_activation_"
                   "no_production_promotion"),
    }


def _aware(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo is not None else None


def load_certified_ohlcv_bars(bundle_json: str | Path,
                              repo_root: str | Path | None = None,
                              symbols: set[str] | None = None,
                              start_date: str | None = None,
                              end_date: str | None = None,
                              decision_cutoff: str | None = None,
                              max_rows: int = 5_000_000
                              ) -> dict[str, Any]:
    """Load OHLCV bars ONLY from an admitted bundle, filtered through
    the per-record certification ledger (eligible == 'ELIGIBLE') and
    the point-in-time cutoff. Returns bars in engine format plus a
    manifest; refuses entirely when the bundle is not admitted."""
    verdict = inspect_release_bundle(bundle_json, repo_root)
    if not verdict["admission_allowed"]:
        return {"status": "BLOCKED", "bars": [], "reasons":
                verdict["reasons"], "verdict": verdict}
    cutoff = _aware(decision_cutoff) if decision_cutoff else None
    if decision_cutoff and cutoff is None:
        return {"status": "BLOCKED", "bars": [],
                "reasons": ["decision_cutoff_not_timezone_aware"],
                "verdict": verdict}

    bundle_path = Path(bundle_json).resolve()
    bundle_dir = bundle_path.parent
    root = Path(repo_root).resolve() if repo_root else bundle_dir.parent
    env = json.loads(bundle_path.read_text())
    payload_roots = env.get("payload_roots") or {}
    payload_sha256 = env.get("payload_sha256") or {}
    elig = env.get("record_eligibility") or {}

    # per-record eligibility set from certification ledger
    eligible_keys: set[tuple[str, str]] = set()
    ledger_rel = elig.get("certification_ledger")
    if not ledger_rel:
        return {"status": "BLOCKED", "bars": [],
                "reasons": ["certification_ledger_unreferenced"],
                "verdict": verdict}
    lf = _resolve_payload_root(bundle_dir, str(ledger_rel),
                               payload_roots, root)
    if lf is None or not lf.is_file():
        return {"status": "BLOCKED", "bars": [],
                "reasons": ["certification_ledger_missing"],
                "verdict": verdict}
    ledger_sha = elig.get("certification_ledger_sha256")
    if ledger_sha and _sha256_file(lf) != str(ledger_sha):
        return {"status": "BLOCKED", "bars": [],
                "reasons": ["certification_ledger_sha256_mismatch"],
                "verdict": verdict}
    with lf.open(newline="") as fh:
        for rec in csv.DictReader(fh):
            if str(rec.get("eligible", "")).strip().upper() == "ELIGIBLE":
                eligible_keys.add((str(rec.get("symbol", "")).strip().upper(),
                                   str(rec.get("trade_date", "")).strip()))
    if not eligible_keys:
        return {"status": "BLOCKED", "bars": [],
                "reasons": ["certification_ledger_no_eligible_rows"],
                "verdict": verdict}

    bars: list[dict[str, Any]] = []
    quarantined = 0
    ohlcv_files = sorted(
        rel for rel in payload_sha256
        if "/canonical/" in f"/{rel}" or str(rel).startswith("canonical/"))
    for rel in ohlcv_files:
        f = _resolve_payload_root(bundle_dir, rel, payload_roots, root)
        if f is None or not f.is_file():
            continue  # already flagged by inspect
        with f.open(newline="") as fh:
            reader = csv.DictReader(fh)
            missing = [c for c in _OHLCV_COLUMNS if c not in (reader.fieldnames or [])]
            if missing:
                return {"status": "BLOCKED", "bars": [],
                        "reasons": [f"ohlcv_missing_columns:{rel}:{missing}"],
                        "verdict": verdict}
            for rec in reader:
                if len(bars) >= max_rows:
                    return {"status": "BLOCKED", "bars": [],
                            "reasons": ["row_cap_exceeded"],
                            "verdict": verdict}
                sym = str(rec.get("symbol", "")).strip().upper()
                sdate = str(rec.get("session_date", "")).strip()
                if symbols and sym not in symbols:
                    continue
                if start_date and sdate < start_date:
                    continue
                if end_date and sdate > end_date:
                    continue
                if (sym, sdate) not in eligible_keys:
                    quarantined += 1
                    continue
                avail = _aware(rec.get("available_at"))
                if avail is None:
                    quarantined += 1
                    continue
                if cutoff is not None and avail > cutoff:
                    quarantined += 1  # future information — fail closed
                    continue
                try:
                    bars.append({
                        "symbol": sym, "date": sdate,
                        "open": str(rec["open"]), "high": str(rec["high"]),
                        "low": str(rec["low"]), "close": str(rec["close"]),
                        "volume": str(rec.get("volume", "0")),
                        "evidence_status": "verified",
                        "source_id": "canonical_release_bundle",
                        "evidence_id": f"{env.get('bundle_id')}:{rel}:{sdate}:{sym}",
                        "available_at": rec["available_at"],
                    })
                except (KeyError, TypeError):
                    quarantined += 1
    return {
        "status": "LOADED",
        "bars": bars,
        "bar_count": len(bars),
        "quarantined_rows": quarantined,
        "symbols": sorted({b["symbol"] for b in bars}),
        "date_range": ([min(b["date"] for b in bars),
                        max(b["date"] for b in bars)]
                       if bars else None),
        "result_label": "HISTORICAL_RESEARCH",
        "production_promotion_allowed": False,
        "verdict": verdict,
        "policy": verdict["policy"],
    }
