"""Resolve Issue #109 turnover source-field mappings into importer manifests.

Reads the hash-pinned Phase 3 reconciliation outputs and recovery registers,
then emits ``nepse-turnover-input/v1`` candidate manifests that
``tools.historical_gap_audit.turnover_candidates`` can consume.  Review-only:
every artifact carries ``admitted_records: 0`` / ``admitted: 0`` semantics and
the canonical ledger is never modified.

Field mapping rules (fail-closed):

- ``mathematical`` sources pair ``candidate_turnover`` with the canonical
  ``canonical_low``/``canonical_high``/``canonical_volume`` bounds from the
  same verified row.  Keys whose candidate and canonical volumes conflict
  (Phase 3 ``volume_conflicts.csv``) are excluded from this source because the
  volume basis is disputed.
- ``floorsheet`` sources pair ``reconstructed_turnover`` with the
  ``reconstructed_low``/``reconstructed_high``/``reconstructed_volume`` bounds
  from the same verified row.
- ``direct`` sources pair ``local_turnover`` with canonical bounds joined by
  exact key from the mathematical validation register.  Keys without joined
  bounds stay unresolved.
- Rows that cannot produce a complete ``amount``/``low``/``high``/``volume``
  mapping are excluded and listed in ``excluded_keys.csv``; conflicting
  observations across sources are preserved as separate importer observations
  rather than resolved here.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

try:
    from . import turnover_candidates as tc
except ImportError:  # direct script execution
    import turnover_candidates as tc

SCHEMA_PACKAGE = "issue109-candidate-package/v1"
SCHEMA_MANIFEST = "nepse-turnover-input/v1"
OUT_FIELDS = ["symbol", "security_id", "trade_date", "amount", "low", "high", "volume"]

# Roles whose expected SHA-256 is supplied by the caller (pin manifests).
REQUIRED_ROLES = (
    "universe", "primary", "reconciled", "math", "floorsheet", "local",
    "volume_conflicts", "ledger",
)

COHORT_CLAIMS = {"primary": 104031, "reconciled": 22816, "residual": 930}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_verified(path: Path, expected_sha256: str) -> list[dict[str, str]]:
    """Read a CSV only after its bytes match the pinned SHA-256."""
    data = path.read_bytes()
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected_sha256.lower():
        raise ValueError(f"SHA-256 mismatch for {path}: expected {expected_sha256}, got {actual}")
    return list(tc.csv_rows(data, set()))


def key_of(row: dict[str, str]) -> tuple[str, str, str]:
    return (row["symbol"].strip(), row["security_id"].strip(),
            row["trade_date"].strip())


def dec(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def usable(amount: Decimal | None, low: Decimal | None, high: Decimal | None,
           volume: Decimal | None) -> bool:
    return (amount is not None and amount > 0 and low is not None and high is not None
            and 0 < low <= high and volume is not None and volume > 0
            and volume == volume.to_integral_value())


def _index(rows: list[dict[str, str]], label: str) -> dict[tuple[str, str, str], dict[str, str]]:
    index: dict[tuple[str, str, str], dict[str, str]] = {}
    for row in rows:
        k = key_of(row)
        if k in index:
            raise ValueError(f"duplicate {label} key: {k!r}")
        index[k] = row
    return index


def resolve(inputs: dict[str, tuple[Path, str]], outdir: Path,
            cohort_claims: dict[str, int] | None = None) -> dict:
    """Build the candidate package. ``inputs`` maps role -> (path, sha256)."""
    cohort_claims = cohort_claims or COHORT_CLAIMS
    missing_roles = [r for r in REQUIRED_ROLES if r not in inputs]
    if missing_roles:
        raise ValueError(f"missing input roles: {missing_roles}")

    loaded: dict[str, list[dict[str, str]]] = {}
    for role in REQUIRED_ROLES:
        path, expected = inputs[role]
        loaded[role] = read_verified(Path(path), expected)

    universe_rows = loaded["universe"]
    universe = _index(universe_rows, "universe")
    ledger_missing = {
        key_of(r) for r in loaded["ledger"]
        if (r.get("turnover_evidence") or "").strip() == "SOURCE_TURNOVER_MISSING"
    }
    if set(universe) != ledger_missing:
        raise ValueError("universe keys do not equal the ledger SOURCE_TURNOVER_MISSING set")

    primary = _index(loaded["primary"], "primary")
    primary_keys = set(primary) & set(universe)
    if len(primary_keys) != len(primary):
        raise ValueError("primary cohort contains keys outside the universe")

    reconciled_keys: set[tuple[str, str, str]] = set()
    short = {}
    for k in universe:
        short.setdefault((k[0], k[2]), []).append(k)
    for row in loaded["reconciled"]:
        candidates = short.get((row["symbol"].strip(), row["trade_date"].strip()), [])
        if len(candidates) != 1:
            raise ValueError(f"ambiguous reconciled identity: {row['symbol']}/{row['trade_date']}")
        reconciled_keys.add(candidates[0])
    residual_keys = set(universe) - primary_keys - reconciled_keys
    cohort_sizes = {"primary": len(primary_keys), "reconciled": len(reconciled_keys),
                    "residual": len(residual_keys)}
    if cohort_sizes != cohort_claims:
        raise ValueError(f"cohort partition mismatch: {cohort_sizes} != {cohort_claims}")
    cohort_of = ({k: "primary" for k in primary_keys}
                 | {k: "reconciled" for k in reconciled_keys}
                 | {k: "residual" for k in residual_keys})

    volume_conflict_keys = {key_of(r) for r in loaded["volume_conflicts"]}
    math_idx = _index(loaded["math"], "math")
    floor_idx = _index(loaded["floorsheet"], "floorsheet")
    local_idx = _index(loaded["local"], "local")

    emitted: dict[tuple[str, str], list[dict[str, str]]] = {}
    skip_reasons: Counter = Counter()

    def emit(kind: str, cohort_key, amount, low, high, volume):
        cohort = cohort_of[cohort_key]
        emitted.setdefault((kind, cohort), []).append({
            "symbol": cohort_key[0], "security_id": cohort_key[1],
            "trade_date": cohort_key[2],
            "amount": format(amount.normalize(), "f"),
            "low": format(low.normalize(), "f"),
            "high": format(high.normalize(), "f"),
            "volume": format(volume.normalize(), "f"),
        })

    for k in sorted(universe):
        # mathematical: candidate_turnover + canonical bounds/volume, same row
        m = math_idx.get(k)
        if m is not None and k not in volume_conflict_keys:
            vals = (dec(m.get("candidate_turnover")), dec(m.get("canonical_low")),
                    dec(m.get("canonical_high")), dec(m.get("canonical_volume")))
            if usable(*vals):
                emit("mathematical", k, *vals)
            else:
                skip_reasons["math_fields_incomplete"] += 1
        elif m is not None:
            skip_reasons["math_volume_conflict_excluded"] += 1
        # floorsheet: reconstructed_* fields, same row
        f = floor_idx.get(k)
        if f is not None:
            vals = (dec(f.get("reconstructed_turnover")), dec(f.get("reconstructed_low")),
                    dec(f.get("reconstructed_high")), dec(f.get("reconstructed_volume")))
            if usable(*vals):
                emit("floorsheet", k, *vals)
            else:
                skip_reasons["floorsheet_fields_incomplete"] += 1
        # direct: local_turnover + canonical bounds joined by exact key
        lo = local_idx.get(k)
        if lo is not None:
            amount = dec(lo.get("local_turnover"))
            if amount is not None and amount > 0 and k not in volume_conflict_keys and m is not None:
                low, high, volume = dec(m.get("canonical_low")), dec(m.get("canonical_high")), dec(m.get("canonical_volume"))
                if usable(amount, low, high, volume):
                    emit("direct", k, amount, low, high, volume)
                else:
                    skip_reasons["local_bounds_unjoined"] += 1
            else:
                skip_reasons["local_unmapped"] += 1

    emitted_keys = {key_of(r) for rows in emitted.values() for r in rows}
    excluded = sorted(set(universe) - emitted_keys)
    status_of = {key_of(r): (r.get("consolidated_status") or "").strip()
                 for r in universe_rows}

    outdir.mkdir(parents=True, exist_ok=True)
    sources_dir = outdir / "sources"
    sources_dir.mkdir(exist_ok=True)

    manifest_sources = []
    kind_rows = Counter()
    for (kind, cohort), rows in sorted(emitted.items()):
        if not rows:
            continue
        rows.sort(key=lambda r: (r["symbol"], r["security_id"], r["trade_date"]))
        name = f"{kind}_{cohort}.csv"
        path = sources_dir / name
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=OUT_FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        digest = sha256_file(path)
        kind_rows[kind] += len(rows)
        manifest_sources.append({
            "id": f"issue109-{kind}-{cohort}-20261211",
            "path": f"sources/{name}",
            "sha256": digest,
            "rows": len(rows),
            "columns": {f: f for f in OUT_FIELDS},
            "lineage": f"issue109-phase3/{kind}-validation-20261208",
            "basis": "RAW_UNADJUSTED",
            "coverage": "partial",
            "kind": kind,
            "cohort": cohort,
            "revision": "none",
        })

    manifest = {"schema": SCHEMA_MANIFEST, "sources": manifest_sources}
    manifest_path = outdir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                             encoding="utf-8")

    with (outdir / "excluded_keys.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["symbol", "security_id", "trade_date", "consolidated_status", "reason"])
        for k in excluded:
            writer.writerow([*k, status_of.get(k, ""), "NO_MAPPABLE_SOURCE_FIELDS"])

    report = {
        "schema": SCHEMA_PACKAGE,
        "admitted_records": 0,
        "admitted": 0,
        "certified": 0,
        "production": "HOLD",
        "ai_buy": "DISABLED",
        "cohort_partition": cohort_sizes,
        "universe_keys": len(universe),
        "emitted_observations": sum(kind_rows.values()),
        "emitted_keys": len(emitted_keys),
        "excluded_keys": len(excluded),
        "rows_by_kind": dict(sorted(kind_rows.items())),
        "rows_by_source": {s["id"]: s["rows"] for s in manifest_sources},
        "skip_reasons": dict(sorted(skip_reasons.items())),
        "excluded_status_counts": dict(sorted(Counter(status_of[k] for k in excluded).items())),
        "volume_conflict_keys_in_universe": len(volume_conflict_keys & set(universe)),
        "input_sha256": {role: inputs[role][1] for role in REQUIRED_ROLES},
        "manifest_sha256": sha256_file(manifest_path),
    }

    # Package manifest covers payload artifacts only; the report files are
    # metadata written after hashing so their recorded digests cannot go stale.
    package_files = {}
    for path in sorted(outdir.rglob("*")):
        if (path.is_file() and path.name not in
                {"package_manifest.json", "mapping_report.json"}):
            package_files[str(path.relative_to(outdir))] = {
                "sha256": sha256_file(path), "bytes": path.stat().st_size}
    package = {
        "schema": SCHEMA_PACKAGE,
        "manifest_schema": SCHEMA_MANIFEST,
        "admitted_records": 0,
        "admitted": 0,
        "production": "HOLD",
        "ai_buy": "DISABLED",
        "files": package_files,
    }
    (outdir / "package_manifest.json").write_text(
        json.dumps(package, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["package_manifest_sha256"] = sha256_file(outdir / "package_manifest.json")
    report["package_files"] = package_files
    (outdir / "mapping_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def _phase3_inputs(phase3_dir: Path, ledger: Path, ledger_sha256: str) -> dict[str, tuple[Path, str]]:
    manifest_path = phase3_dir / "evidence_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    inputs = manifest.get("inputs", {})
    outputs = manifest.get("outputs", {})

    def by_suffix(suffix: str) -> tuple[Path, str]:
        matches = [(Path(p), v["sha256"]) for p, v in inputs.items()
                   if Path(p).name == suffix]
        if len(matches) != 1:
            raise ValueError(f"expected exactly one phase3 input named {suffix}, got {len(matches)}")
        return matches[0]

    def by_output(name: str) -> tuple[Path, str]:
        if name not in outputs:
            raise ValueError(f"phase3 manifest missing output {name}")
        return phase3_dir / name, outputs[name]

    reconciled_path, reconciled_sha = by_suffix("additional_unique_turnover_candidates.csv")
    math_path, math_sha = by_suffix("turnover_mathematical_validation.csv")
    floor_path, floor_sha = by_suffix("historical_floorsheet_turnover_reconstruction.csv")
    local_path, local_sha = by_suffix("local_turnover_canonical_review.csv")

    primary_dir = math_path.parent.parent / "turnover_reconciliation_20261208"
    # The primary cohort register lives beside the recovery registers; its
    # consolidated manifest pins the exact output bytes.
    consolidated_manifest = primary_dir / "consolidated_multi_evidence_manifest.json"
    primary_sha = json.loads(consolidated_manifest.read_text(encoding="utf-8"))["output_sha256"]
    primary_path = primary_dir / "consolidated_multi_evidence_104031.csv"

    universe_path, universe_sha = by_output("integrated_candidate_evidence.csv")
    vc_path, vc_sha = by_output("volume_conflicts.csv")
    return {
        "universe": (universe_path, universe_sha),
        "primary": (primary_path, primary_sha),
        "reconciled": (reconciled_path, reconciled_sha),
        "math": (math_path, math_sha),
        "floorsheet": (floor_path, floor_sha),
        "local": (local_path, local_sha),
        "volume_conflicts": (vc_path, vc_sha),
        "ledger": (ledger, ledger_sha256),
    }


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase3-dir", required=True, type=Path,
                        help="Directory containing issue109_phase3 evidence_manifest.json")
    parser.add_argument("--ledger", required=True, type=Path,
                        help="Pinned canonical_record_certification CSV")
    parser.add_argument("--ledger-sha256", required=True)
    parser.add_argument("--outdir", required=True, type=Path,
                        help="Fresh output directory for the candidate package")
    args = parser.parse_args()
    if args.outdir.exists() and any(args.outdir.iterdir()):
        raise SystemExit("output directory must be fresh")
    inputs = _phase3_inputs(args.phase3_dir, args.ledger, args.ledger_sha256)
    report = resolve(inputs, args.outdir)
    print(json.dumps({k: report[k] for k in
                      ("universe_keys", "emitted_observations", "emitted_keys",
                       "excluded_keys", "rows_by_kind", "admitted_records")},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
