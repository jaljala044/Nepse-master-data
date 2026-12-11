"""Build a review-only recovered-turnover overlay from pinned CSV evidence."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path

OWNER_REF = "121bc020f00be6e88a3bf2e85f1a7f3788219349"
OWNER_PATH = "evidence/owner_turnover_20261211_v2/final_9_owner_corrections.csv"
OWNER_SHA256 = "aff75654434bffb2bf4cde44b581d48f52d86a70665c056a274c171a64c5b821"
COHORT_CLAIMS = {"primary": 104031, "reconciled": 22816, "residual": 930}
FIELDS = {"symbol", "security_id", "trade_date", "amount", "low", "high", "volume"}
META = {"id", "path", "sha256", "rows", "columns", "lineage", "basis", "coverage", "kind", "cohort", "revision"}
OWNER_COLUMNS = {"symbol": "symbol", "trade_date": "trade_date", "amount": "owner_turnover_npr",
                 "low": "reported_low", "high": "reported_high", "volume": "reported_volume"}


def snapshot(path, digest):
    raw = path.read_bytes()
    if not isinstance(digest, str) or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"SHA-256 mismatch for {path.name}")
    return raw


def csv_rows(raw, required):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    columns = reader.fieldnames
    if not columns or len(set(columns)) != len(columns) or not required <= set(columns):
        raise ValueError("missing or duplicate CSV columns")
    for row in reader:
        if None in row or None in row.values():
            raise ValueError("ragged CSV row")
        yield row


def load_manifest(path, digest):
    raw = snapshot(path, digest)
    manifest = json.loads(raw)
    if (not isinstance(manifest, dict) or manifest.get("schema") != "nepse-turnover-input/v1"
            or not isinstance(manifest.get("sources"), list) or not manifest["sources"]):
        raise ValueError("expected nepse-turnover-input/v1 manifest with sources")
    sources = []
    seen = set()
    root = path.parent.resolve()
    for source in manifest["sources"]:
        if not isinstance(source, dict) or set(source) != META:
            raise ValueError("invalid source manifest fields")
        if any(not isinstance(source[k], str) or not source[k].strip()
               for k in META - {"rows", "columns"}):
            raise ValueError("blank source metadata")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", source["id"]) or source["id"] in seen:
            raise ValueError("duplicate or invalid source ID")
        seen.add(source["id"])
        columns = source["columns"]
        if (not isinstance(columns, dict) or not FIELDS <= columns.keys()
                or not columns.keys() <= FIELDS | {"control_amount"}
                or any(not isinstance(v, str) or not v for v in columns.values())
                or len(set(columns.values())) != len(columns)):
            raise ValueError("invalid column mapping")
        if (type(source["rows"]) is not int or source["rows"] < 1
                or source["basis"] not in {"RAW_UNADJUSTED", "ADJUSTED", "UNKNOWN"}
                or source["kind"] not in {"mathematical", "floorsheet", "direct"}
                or source["coverage"] not in {"complete", "partial", "unknown"}
                or source["cohort"] not in COHORT_CLAIMS or source["revision"] not in {"v1", "v2", "none"}):
            raise ValueError("invalid source classification")
        rel = Path(source["path"])
        resolved = (root / rel).resolve()
        if rel.is_absolute() or not resolved.is_relative_to(root):
            raise ValueError("source must be within the manifest directory")
        sources.append((source, resolved))
    if len({p for _, p in sources}) != len(sources):
        raise ValueError("duplicate source file")
    return sources


def number(value):
    value = value.strip()
    if not re.fullmatch(r"[0-9]{1,20}(?:\.[0-9]{1,8})?", value):
        raise ValueError(f"invalid unsigned decimal: {value!r}")
    return Decimal(value)


def observation(row, source, ordinal, identity, *, owner=False):
    amount, low, high, volume = (number(row[n]) for n in ("amount", "low", "high", "volume"))
    if low <= 0 or high < low or volume != volume.to_integral_value():
        raise ValueError(f"invalid raw low/high/volume for {identity}")
    no_trade = owner and row["owner_trade_status"] == "OWNER_CONFIRMED_NO_TRADE"
    if no_trade:
        if amount != 0 or row["owner_ohlc_override"] != "NULL_NO_TRADE" or row["owner_volume_override"] != "0":
            raise ValueError("inconsistent owner no-trade assertion")
    elif amount <= 0 or volume <= 0:
        raise ValueError(f"nonpositive traded turnover or volume for {identity}")
    with localcontext() as context:
        context.prec = 64
        bounds = not no_trade and low * volume <= amount <= high * volume
    reasons = {"INDEPENDENT_LINEAGE_UNVERIFIED"}
    if source["basis"] != "RAW_UNADJUSTED":
        reasons.add("RAW_BASIS_UNVERIFIED")
    if source["coverage"] != "complete":
        reasons.add("SESSION_COVERAGE_INCOMPLETE")
    if source["kind"] == "mathematical":
        reasons.add("ARITHMETIC_CANDIDATE_ONLY")
    if not bounds and not no_trade:
        reasons.add("TURNOVER_OUTSIDE_OHLCV_BOUNDS")
    if no_trade:
        reasons.add("OWNER_NO_TRADE_UNCONFIRMED")
    if owner and row["duplicate_status"] == "SUSPECTED_REPEAT":
        reasons.add("ADJACENT_REPEAT_REVIEW")
    if owner and row["turnover_check"] == "EXTREME_PRICE_CONFLICT_HOLD":
        reasons.add("EXTREME_PRICE_CONFLICT_HOLD")
    control = number(row["control_amount"]) if row.get("control_amount") else None
    return dict(zip(("symbol", "security_id", "trade_date"), identity),
                source_id=source["id"], source_sha256=source["sha256"], source_row=ordinal,
                lineage=source["lineage"], cohort=source["cohort"], revision=source["revision"],
                kind=source["kind"], basis=source["basis"], coverage=source["coverage"],
                amount_npr=str(amount.normalize()) if amount else "0",
                reported_low=row["low"], reported_high=row["high"], reported_volume=row["volume"],
                effective_open=None if no_trade else "", effective_high=None if no_trade else "",
                effective_low=None if no_trade else "", effective_close=None if no_trade else "",
                effective_volume="0" if no_trade else "", trading_candle=False if no_trade else None,
                candidate_state="OWNER_NO_TRADE_ASSERTION" if no_trade else "OBSERVED_AMOUNT",
                arithmetic_pass=bounds, control_exact=(amount == control) if control is not None else None,
                blockers=sorted(reasons), certified=False, admitted=False,
                **({"raw_owner_ohlcv": {k: row["reported_" + k] for k in ("open", "high", "low", "close", "volume")}}
                   if owner else {}))


def reconcile(ledger, sidecar, inputs, owner_path=None):
    """Join exact keys. Only pinned #108 owner rows may resolve a missing ID."""
    canonical = {(r["symbol"], r["security_id"], r["trade_date"]): r for r in ledger}
    if len(canonical) != len(ledger) or any(not all(k) for k in canonical):
        raise ValueError("ambiguous canonical identity")
    missing = {k for k, r in canonical.items() if r["turnover_evidence"] == "SOURCE_TURNOVER_MISSING"}
    present = {(r["symbol"], r["security_id"], r["trade_date"]) for r in sidecar}
    if len(present) != len(sidecar) or present != canonical.keys() - missing:
        raise ValueError("pinned turnover sidecar does not partition the ledger")
    by_date = defaultdict(list)
    if owner_path:
        for key in canonical:
            by_date[key[0], key[2]].append(key)
    grouped = defaultdict(list)
    sources = []
    streams = [(source, path, False) for source, path in inputs]
    if owner_path:
        streams.append((dict(id="owner-pr108-v2", sha256=OWNER_SHA256, rows=9, columns=OWNER_COLUMNS,
                             lineage="owner_assertion", basis="RAW_UNADJUSTED", coverage="unknown",
                             kind="owner", cohort="residual", revision="none"),
                        owner_path, True))
    owner_total = Decimal(0)
    for source, path, owner in streams:
        raw = snapshot(path, source["sha256"])
        columns = source["columns"]
        seen = set()
        raw_owner_fields = {"owner_trade_status", "owner_ohlc_override", "owner_volume_override",
                            "turnover_check", "duplicate_status", "reported_open", "reported_close"}
        for ordinal, raw_row in enumerate(csv_rows(raw, set(columns.values()) | (raw_owner_fields if owner else set())), 2):
            row = {field: raw_row[column] for field, column in columns.items()}
            if owner:
                row.update({field: raw_row[field] for field in raw_owner_fields | {"reported_low", "reported_high", "reported_volume"}})
            day = row["trade_date"]
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError("noncanonical trade date")
            if owner:
                matches = by_date[row["symbol"], day]
                if len(matches) != 1:
                    raise ValueError("ambiguous or orphan owner identity")
                identity = matches[0]
                owner_total += number(row["amount"])
            else:
                identity = row["symbol"], row["security_id"], day
            if identity in seen or identity not in missing:
                raise ValueError(f"duplicate, orphan, or source-present identity: {identity!r}")
            seen.add(identity)
            grouped[identity].append(observation(row, source, ordinal, identity, owner=owner))
        if len(seen) != source["rows"]:
            raise ValueError(f"row count mismatch for {source['id']}")
        sources.append({k: source[k] for k in META - {"path"}} | {"bytes": len(raw)})
    if owner_path and owner_total != Decimal(796719):
        raise ValueError("owner total does not match exact PR #108")
    register, evidence, cohorts = [], [], Counter()
    revisions = {"v1": defaultdict(list), "v2": defaultdict(list)}
    for identity, obs in sorted(grouped.items()):
        obs.sort(key=lambda r: (r["source_id"], r["source_row"]))
        evidence.extend(obs)
        for r in obs:
            if r["revision"] in revisions:
                revisions[r["revision"]][identity].append(r["control_exact"])
        labels = sorted({r["cohort"] for r in obs})
        cohort = labels[0] if len(labels) == 1 else "COHORT_OVERLAP"
        cohorts[cohort] += 1
        states = {(r["candidate_state"], r["amount_npr"]) for r in obs}
        conflict = len(states) > 1
        blockers = {b for r in obs for b in r["blockers"]}
        if conflict:
            blockers.add("CONFLICTING_OBSERVATIONS")
        if len(labels) != 1:
            blockers.add("COHORT_OVERLAP")
        register.append(dict(zip(("symbol", "security_id", "trade_date"), identity),
                             cohort=cohort, observations=len(obs), conflict=conflict,
                             arithmetic_pass=all(r["arithmetic_pass"] for r in obs),
                             blockers="|".join(sorted(blockers)), certified=False, admitted=False))
    shared = revisions["v1"].keys() & revisions["v2"].keys()
    counts = {v: sum(any(flag is True for flag in matches[k]) for k in shared)
              for v, matches in revisions.items()}
    return register, evidence, {
        "legacy_source_present": len(present), "legacy_source_missing": len(missing),
        "candidate_present": len(register), "current_candidate_missing": len(missing) - len(register),
        "arithmetic_pass_keys": sum(r["arithmetic_pass"] for r in register),
        "conflicting_keys": sum(r["conflict"] for r in register), "observations": len(evidence),
        "flagged_key_counts": dict(sorted(Counter(
            blocker for r in register for blocker in r["blockers"].split("|") if blocker
        ).items())),
        "independently_corroborated": 0, "certified": 0, "admitted_records": 0,
        "production": "HOLD", "ai_buy": "DISABLED",
        "owner_total_npr": str(owner_total) if owner_path else None,
        "owner_cohort_claims": COHORT_CLAIMS, "observed_cohort_counts": dict(sorted(cohorts.items())),
        "residual_observed_distinct_keys_by_kind": {
            kind: len({(r["symbol"], r["security_id"], r["trade_date"]) for r in evidence
                       if r["cohort"] == "residual" and r["kind"] == kind})
            for kind in ("mathematical", "floorsheet", "owner", "direct")
        },
        "owner_cohort_claims_verified": False,
        "revision_comparison": {"status": ("PARTIAL_OR_REVIEW" if shared else "NO_SHARED_KEYS_OBSERVED"),
                                "expected_shared_keys": 1966, "shared_keys": len(shared), "exact_on_shared_keys": counts,
                                "v1_only_keys": len(revisions["v1"]) - len(shared),
                                "v2_only_keys": len(revisions["v2"]) - len(shared)},
        "sources": sorted(sources, key=lambda s: s["id"]),
    }


def write_reports(directory, register, evidence, summary):
    # Fresh output only; a completed manifest is written last.
    directory.mkdir(parents=True, exist_ok=False)
    fields = ("symbol", "security_id", "trade_date", "cohort", "observations", "conflict",
              "arithmetic_pass", "blockers", "certified", "admitted")
    with (directory / "candidate_register.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(register)
    with (directory / "observations.jsonl").open("w", encoding="utf-8") as f:
        for row in evidence:
            f.write(json.dumps(row, sort_keys=True) + "\n")
    outputs = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(directory.iterdir())}
    (directory / "manifest.json").write_text(
        json.dumps({"schema": "nepse-turnover-candidate/v1", "outputs_sha256": outputs, **summary},
                   sort_keys=True, indent=2) + "\n", encoding="utf-8")
