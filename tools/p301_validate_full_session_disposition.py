#!/usr/bin/env python3
"""Validate the committed P301 3,576-session disposition and 9 extras."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path


# Python removes assert statements under -O. This validator relies on
# assertions for evidence integrity, so optimized execution must fail closed.
if not __debug__:
    raise RuntimeError(
        "P301 validator refuses Python -O/-OO execution; run without optimization"
    )


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
RECON_OUTPUT_DIRECTORY = Path("evidence/p296_chronology_ohlcv")
EXPECTED_STATUSES = {
    "VERIFIED_OPEN",
    "PROJECT_ACCEPTED_OPEN",
    "VERIFIED_EXCEPTIONAL_OPEN",
}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def git_blob_sha1(data: bytes) -> str:
    header = f"blob {len(data)}\0".encode("ascii")
    return hashlib.sha1(header + data).hexdigest()


def path_lineages(source_paths: str) -> list[str]:
    found = set()
    for path in filter(None, source_paths.split(";")):
        if "kaggle_floorsheet" in path:
            found.add("KAGGLE_FLOORSHEET")
        elif "rajeevpaudel_floorsheet_raw" in path:
            found.add("RAJEEVPAUDEL_FLOORSHEET")
        elif "chukul_floorsheet" in path:
            found.add("CHUKUL_FLOORSHEET")
        elif "srijan_nepse_data/daily" in path:
            found.add("SRIJAN_EOD")
        else:
            found.add("UNKNOWN_PATH_LINEAGE")
    return sorted(found)


def verify_input_pins(root: Path, input_pins: dict) -> dict[str, str]:
    """Verify the exact Git blob SHA-1 pins before consuming source evidence."""
    if not isinstance(input_pins, dict) or not input_pins:
        raise AssertionError("input_pins must be a non-empty object")

    verified: dict[str, str] = {}
    root = root.resolve()
    for name, pin in input_pins.items():
        assert isinstance(pin, dict), f"{name}: pin must be an object"
        relative_path = pin.get("path")
        expected_sha = pin.get("git_blob_sha1")
        assert isinstance(relative_path, str) and relative_path, f"{name}: missing path"
        assert isinstance(expected_sha, str) and len(expected_sha) == 40, f"{name}: invalid Git blob SHA-1"
        assert all(char in "0123456789abcdef" for char in expected_sha), f"{name}: invalid Git blob SHA-1"
        path = (root / relative_path).resolve()
        assert path.is_relative_to(root), f"{name}: path escapes repository root"
        assert path.is_file(), f"{name}: pinned input is missing: {relative_path}"
        actual_sha = git_blob_sha1(path.read_bytes())
        assert actual_sha == expected_sha, (
            f"{name}: Git blob SHA-1 mismatch for {relative_path}: "
            f"expected {expected_sha}, got {actual_sha}"
        )
        verified[name] = actual_sha
    return verified


def verify_recon_output(root: Path, date: str, row: dict[str, str]) -> None:
    relative_path = RECON_OUTPUT_DIRECTORY / f"{date}.csv"
    assert row["recon_output_path"] == relative_path.as_posix(), (
        f"{date}: output path does not match ledger date"
    )
    path = root / relative_path
    assert path.is_file(), f"{date}: missing pinned P296 output"
    data = path.read_bytes()
    assert len(data) == int(row["recon_output_bytes"]), f"{date}: output byte-size mismatch"
    assert git_blob_sha1(data) == row["recon_output_git_blob_sha1"], (
        f"{date}: output Git blob SHA-1 mismatch"
    )


def validate(root: Path = ROOT) -> dict:
    evidence = root / "evidence"
    manifest_path = evidence / "p301_full_session_disposition_2026-12-16.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    verified_input_pins = verify_input_pins(root, manifest.get("input_pins"))

    calendar = read_csv(evidence / "session_calendar_extension_2026-11-29.csv")
    missing_source = read_csv(evidence / "p301_missing_sessions_ledger.csv")
    ledger = read_csv(evidence / "p301_full_session_disposition_2026-12-16.csv")
    extras = read_csv(evidence / "p301_extra_recon_dates_2026-12-16.csv")
    pit = json.loads((evidence / "p297_pit_gate_v2.json").read_text())
    p301 = json.loads((evidence / "p301_session_reconciliation.json").read_text())

    expected = {
        row["date"] for row in calendar
        if row.get("calendar_status") in EXPECTED_STATUSES
    }
    missing_map = {row["date"]: row for row in missing_source}
    ledger_map = {row["date"]: row for row in ledger}
    extra_dates = set(pit["extra_recon"])
    recon_dir = root / RECON_OUTPUT_DIRECTORY
    recon_files = {
        path.stem: path for path in recon_dir.glob("*.csv")
        if len(path.stem) == 10
    }
    expected_recon = expected & set(recon_files)
    expected_missing = expected - set(recon_files)
    floor_missing = 0
    daily_only = 0

    assert len(expected) == 3576, f"expected denominator {len(expected)} != 3576"
    assert len(ledger) == 3576 and len(ledger_map) == 3576, "ledger rows/dates are not unique 3,576"
    assert set(ledger_map) == expected, "ledger date set differs from expected calendar"
    assert len(missing_source) == 941 and len(missing_map) == 941, "P301 missing source ledger is not 941 unique dates"
    assert set(missing_map) == expected_missing, "P301 missing dates do not equal expected minus P296 outputs"
    assert len(expected_recon) == 2635, f"expected P296 outputs {len(expected_recon)} != 2635"
    assert len(recon_files) == 2644, f"P296 output files {len(recon_files)} != 2644"
    assert len(extra_dates) == 9 and len(extras) == 9, "extra date ledger must contain 9 dates"
    assert {row["date"] for row in extras} == extra_dates, "extra date ledger differs from P297"
    assert not (extra_dates & expected), "extra dates overlap expected-open denominator"
    assert p301["expected_sessions"] == 3576
    assert p301["recon_v2_dates"] == 2644
    assert p301["missing"] == 941
    assert p301["extra"] == 9
    assert p301["missing_with_source_evidence"] == 941
    assert p301["missing_no_source"] == 0
    assert pit["tested"] == 2635 and pit["extra_count"] == 9

    for date, row in ledger_map.items():
        assert row["admitted_records"] == "0", f"{date}: unexpected admission"
        assert "NO_TRADE" not in row["disposition"], f"{date}: unsupported no-trade disposition"
        if date in expected_recon:
            verify_recon_output(root, date, row)
            assert row["disposition"] == "RECON_OUTPUT_PRESENT"
            assert row["source_symbol_coverage_status"] == "SEE_P296_OUTPUT_ROWS"
        else:
            source = missing_map[date]
            paths = [p for p in source["source_paths"].split(";") if p]
            assert len(paths) == int(source["sources_found"]), f"{date}: source path count mismatch"
            assert row["source_paths"] == source["source_paths"], f"{date}: source paths changed"
            assert row["raw_source_sha256_status"] == "RAW_SOURCE_NOT_COMMITTED_TO_BRANCH"
            assert row["source_symbol_coverage_status"] == "NOT_VERIFIED_RAW_SOURCE_NOT_COMMITTED"
            assert row["source_lineage_status"] == "PATH_INDICATED_ONLY_NOT_INDEPENDENTLY_VERIFIED"
            assert row["source_lineages_path_indicated"] == ";".join(path_lineages(source["source_paths"]))
            assert "NO_TRADE" not in row["reason"]
            if any("floorsheet" in p.lower() for p in paths):
                floor_missing += 1
                assert row["disposition"] == "MISSING_RECON_OUTPUT_FLOORSHEET_PATH_INDICATED"
            else:
                daily_only += 1
                assert row["disposition"] == "MISSING_RECON_OUTPUT_DAILY_BAR_PATH_INDICATED"

    for row in extras:
        verify_recon_output(root, row["date"], row)
        assert row["disposition"] == "EXTRA_RECON_DATE_REVIEW_REQUIRED"
        assert row["admitted_records"] == "0"

    assert floor_missing == 172, f"floorsheet-source missing dates {floor_missing} != 172"
    assert daily_only == 769, f"daily-bars-only missing dates {daily_only} != 769"
    return {
        "expected_open_sessions": len(expected),
        "expected_recon_output_dates": len(expected_recon),
        "missing_recon_output_dates": len(expected_missing),
        "missing_with_floorsheet_path": floor_missing,
        "missing_daily_bars_only": daily_only,
        "extra_recon_dates": len(extra_dates),
        "p296_output_files": len(recon_files),
        "verified_input_pins": len(verified_input_pins),
        "admitted_records": 0,
        "status": "PASS",
    }


if __name__ == "__main__":
    print(json.dumps(validate(), indent=2, sort_keys=True))
