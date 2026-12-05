"""Read-only, SHA-bound canonical certification blocker audit.

Reads the generation's declared ledger, never alters evidence or promotes
eligibility. All counts are recomputed from source rows; source hash, byte
size and declared count must agree before a result can be returned.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from datetime import date
from pathlib import Path

REQUIRED = (
    "symbol", "security_id", "trade_date", "identity", "lifecycle",
    "session", "source_bytes", "source_provenance", "price_basis",
    "ca_clearance", "point_in_time", "admission_authority",
    "raw_price_eligible", "raw_price_authenticated",
    "adjusted_series_eligible", "turnover_evidence", "eligible",
)
VERIFY_GATES = (
    "identity", "lifecycle", "session", "source_bytes",
    "source_provenance", "ca_clearance", "point_in_time",
    "admission_authority", "raw_price_eligible",
    "raw_price_authenticated", "adjusted_series_eligible",
)
TURNOVER_ALLOWED = "SOURCE_TURNOVER_PRESENT_NOT_CARRIED"


class IntegrityError(ValueError):
    """Manifest, source bytes, format, or certification contradiction."""


def _digest(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    length = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            length += len(chunk)
            digest.update(chunk)
    return digest.hexdigest(), length


def audit(root: Path, manifest_path: Path, ledger_path: str) -> dict:
    root = root.resolve(strict=True)
    manifest_file = (root / manifest_path).resolve(strict=True)
    manifest_file.relative_to(root)
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    matches = [f for f in manifest.get("files", [])
               if f.get("path") == ledger_path]
    if len(matches) != 1:
        raise IntegrityError("ledger_not_uniquely_declared_in_manifest")
    entry = matches[0]
    if entry.get("present") is not True or entry.get("hash_ok") is not True:
        raise IntegrityError("ledger_not_declared_hash_verified")
    rel = entry.get("payload_path")
    if not isinstance(rel, str) or not rel:
        raise IntegrityError("ledger_payload_path_missing")
    file = (root / rel).resolve(strict=True)
    file.relative_to(root)
    sha, size = _digest(file)
    if sha != entry.get("sha256") or size != entry.get("bytes"):
        raise IntegrityError("ledger_sha256_or_size_mismatch")
    if not isinstance(entry.get("rows"), int) or entry["rows"] < 0:
        raise IntegrityError("ledger_row_count_missing")

    statuses = {name: Counter() for name in REQUIRED[3:]}
    blocker_cohorts: Counter[str] = Counter()
    years: Counter[str] = Counter()
    unique_keys = set()
    symbols = set()
    earliest = latest = None
    records = eligible = 0

    with file.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle, strict=True)
        if (reader.fieldnames is None
                or tuple(reader.fieldnames) != REQUIRED):
            raise IntegrityError("ledger_header_schema_mismatch")
        for record in reader:
            if None in record or any(record.get(k) is None for k in REQUIRED):
                raise IntegrityError("ledger_malformed_csv_row")
            key = (record["symbol"], record["security_id"],
                   record["trade_date"])
            if not all(key):
                raise IntegrityError("ledger_empty_record_key")
            if key in unique_keys:
                raise IntegrityError("ledger_duplicate_record_key")
            unique_keys.add(key)
            symbols.add(record["symbol"])
            try:
                day = date.fromisoformat(record["trade_date"]).isoformat()
            except ValueError as exc:
                raise IntegrityError("ledger_invalid_trade_date") from exc
            if day != record["trade_date"]:
                raise IntegrityError("ledger_noncanonical_trade_date")
            earliest = min(earliest, day) if earliest else day
            latest = max(latest, day) if latest else day
            years[day[:4]] += 1
            records += 1
            for field, counter in statuses.items():
                counter[record[field]] += 1
            blocks = [f"{field}={record[field]}" for field in VERIFY_GATES
                      if record[field] != "VERIFIED"]
            if record["price_basis"] != "RAW_UNADJUSTED":
                blocks.append(f"price_basis={record['price_basis']}")
            if record["turnover_evidence"] != TURNOVER_ALLOWED:
                blocks.append(f"turnover_evidence={record['turnover_evidence']}")
            if record["eligible"] not in ("ELIGIBLE", "BLOCKED"):
                raise IntegrityError("ledger_unknown_eligibility_status")
            if record["eligible"] == "ELIGIBLE":
                eligible += 1
                if blocks:
                    raise IntegrityError("eligible_row_has_unverified_gates")
            blocker_cohorts["|".join(sorted(blocks)) or
                            "NO_OBSERVED_GATE_BLOCKERS"] += 1

    if records != entry["rows"]:
        raise IntegrityError("ledger_declared_rows_mismatch")
    return {
        "schema": "nepse-certification-blocker-audit/1",
        "mode": "READ_ONLY_NO_ADMISSION",
        "source": {
            "manifest": str(manifest_path),
            "ledger": ledger_path,
            "sha256": sha, "bytes": size, "declared_rows": entry["rows"],
        },
        "records": records, "unique_record_keys": len(unique_keys),
        "duplicates": records - len(unique_keys), "symbols": len(symbols),
        "earliest_trade_date": earliest, "latest_trade_date": latest,
        "eligible_in_ledger": eligible, "blocked_in_ledger": records-eligible,
        "dimension_statuses": {
            name: dict(sorted(counter.items()))
            for name, counter in statuses.items()},
        "blocking_cohorts": dict(sorted(blocker_cohorts.items())),
        "year_counts": dict(sorted(years.items())),
        "warning": (
            "An admission_authority VERIFIED ledger field does not prove "
            "current owner-signed production release authorization. "
            "No missing CA/PIT/adjusted-series evidence is promoted."),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--ledger-path", required=True,
                        help="logical files[].path declaration")
    args = parser.parse_args(argv)
    try:
        report = audit(args.root, args.manifest, args.ledger_path)
    except (IntegrityError, OSError, ValueError, KeyError) as exc:
        parser.exit(2, f"certification audit rejected: {exc}\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
