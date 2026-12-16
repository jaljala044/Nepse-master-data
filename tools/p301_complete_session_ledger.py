#!/usr/bin/env python3
"""Build the complete P301 expected-session disposition ledger from pinned evidence.

This supplements the existing 941-row missing-only ledger. It does not rerun
chronology reconstruction, infer closed/no-trade dates, or admit data.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
P296_DIR = EV / "p296_chronology_ohlcv"
P296_SUMMARY = EV / "p296_chronology_ohlcv_summary.json"
P297 = EV / "p297_pit_gate_v2.json"
P301_MISSING = EV / "p301_missing_sessions_ledger.csv"
P301_SUMMARY = EV / "p301_session_reconciliation.json"
P306 = EV / "p306_chronology_classification.csv"
OUT = EV / "p301_expected_session_disposition_2026-12-16.csv"
EXTRAS_OUT = EV / "p301_extra_reconciliation_dates_2026-12-16.csv"
SUMMARY_OUT = EV / "p301_expected_session_disposition_summary_2026-12-16.json"

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
EXPECTED = 3576
TESTED = 2635
MISSING = 941
EXTRAS = 9

LEDGER_FIELDS = [
    "date", "expected_session", "disposition", "chronology_class",
    "source", "sources_found", "source_paths", "evidence_path",
    "evidence_sha256", "detail", "reason",
]
EXTRA_FIELDS = [
    "date", "expected_session", "disposition", "chronology_class",
    "source", "evidence_path", "evidence_sha256", "reason",
]


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_rows(p296_paths, p306_rows, missing_rows, extra_dates,
               expected_sessions=EXPECTED, hash_file=sha256_file):
    """Return (expected-session rows, extra-date rows, counts)."""
    p296_by_date = {}
    for path in p296_paths:
        date = Path(path).stem
        if not DATE_RE.fullmatch(date):
            raise ValueError(f"invalid P296 output filename: {path}")
        if date in p296_by_date:
            raise ValueError(f"duplicate P296 date: {date}")
        p296_by_date[date] = Path(path)

    class_map = {}
    for row in p306_rows:
        date = row.get("date", "")
        if not DATE_RE.fullmatch(date) or date in class_map:
            raise ValueError(f"invalid or duplicate P306 classification date: {date}")
        class_map[date] = row

    if set(class_map) != set(p296_by_date):
        raise ValueError("P306 classification dates do not match P296 output dates")

    missing_map = {}
    for row in missing_rows:
        date = row.get("date", "")
        if not DATE_RE.fullmatch(date) or date in missing_map:
            raise ValueError(f"invalid or duplicate missing-ledger date: {date}")
        if row.get("classification") != "MISSING_RECON_OUTPUT":
            raise ValueError(f"unexpected missing-ledger classification: {date}")
        missing_map[date] = row

    extra_set = set(extra_dates)
    if len(extra_set) != len(extra_dates):
        raise ValueError("duplicate P297 extra-reconciliation date")
    if not extra_set <= set(p296_by_date):
        raise ValueError("P297 extra dates are not all present in P296 outputs")

    tested_set = set(p296_by_date) - extra_set
    missing_set = set(missing_map)
    overlap = tested_set & missing_set
    if overlap:
        raise ValueError(f"date appears as both tested and missing: {sorted(overlap)[:5]}")
    if missing_set & extra_set:
        raise ValueError("extra reconciliation date also appears in missing ledger")
    if len(p296_by_date) != TESTED + EXTRAS:
        raise ValueError(f"P296 dates {len(p296_by_date)} != {TESTED + EXTRAS}")
    if len(tested_set) != TESTED:
        raise ValueError(f"tested expected dates {len(tested_set)} != {TESTED}")
    if len(missing_set) != MISSING:
        raise ValueError(f"missing dates {len(missing_set)} != {MISSING}")
    expected_set = tested_set | missing_set
    if len(expected_set) != expected_sessions:
        raise ValueError(f"expected-session union {len(expected_set)} != {expected_sessions}")
    if len(extra_set) != EXTRAS:
        raise ValueError(f"extra dates {len(extra_set)} != {EXTRAS}")

    rows = []
    for date in sorted(tested_set):
        cls = class_map[date]
        path = p296_by_date[date]
        rows.append({
            "date": date,
            "expected_session": "true",
            "disposition": "RECON_OUTPUT_PRESENT",
            "chronology_class": cls.get("class", ""),
            "source": cls.get("source", ""),
            "sources_found": "1",
            "source_paths": str(path),
            "evidence_path": str(path),
            "evidence_sha256": hash_file(path),
            "detail": cls.get("detail", ""),
            "reason": "P296 per-date output exists; P306 chronology class retained; no admission implied.",
        })

    for date in sorted(missing_set):
        src = missing_map[date]
        rows.append({
            "date": date,
            "expected_session": "true",
            "disposition": "MISSING_RECON_OUTPUT",
            "chronology_class": "",
            "source": "P301_MISSING_SESSION_LEDGER",
            "sources_found": src.get("sources_found", ""),
            "source_paths": src.get("source_paths", ""),
            "evidence_path": "",
            "evidence_sha256": "",
            "detail": src.get("classification", ""),
            "reason": "No P296 reconstruction output; listed source presence is preserved as a reference only. Not evidence of zero trades or a closed session.",
        })

    rows.sort(key=lambda r: r["date"])
    extra_rows = []
    for date in sorted(extra_set):
        cls = class_map[date]
        path = p296_by_date[date]
        extra_rows.append({
            "date": date,
            "expected_session": "false",
            "disposition": "EXTRA_RECON_DATE",
            "chronology_class": cls.get("class", ""),
            "source": cls.get("source", ""),
            "evidence_path": str(path),
            "evidence_sha256": hash_file(path),
            "reason": "P296 output exists but P297 classifies this date outside the expected-session denominator; kept separately.",
        })

    counts = {
        "expected_sessions": len(rows),
        "tested_expected_sessions": sum(r["disposition"] == "RECON_OUTPUT_PRESENT" for r in rows),
        "missing_reconstruction_sessions": sum(r["disposition"] == "MISSING_RECON_OUTPUT" for r in rows),
        "extra_reconciliation_dates": len(extra_rows),
        "unique_expected_dates": len({r["date"] for r in rows}),
        "duplicate_expected_dates": len(rows) - len({r["date"] for r in rows}),
        "overlap_with_extra_dates": len({r["date"] for r in rows} & {r["date"] for r in extra_rows}),
    }
    if counts != {
        "expected_sessions": EXPECTED,
        "tested_expected_sessions": TESTED,
        "missing_reconstruction_sessions": MISSING,
        "extra_reconciliation_dates": EXTRAS,
        "unique_expected_dates": EXPECTED,
        "duplicate_expected_dates": 0,
        "overlap_with_extra_dates": 0,
    }:
        raise ValueError(f"denominator reconciliation failed: {counts}")
    return rows, extra_rows, counts


def load_inputs(root: Path):
    ev = root / "evidence"
    p296_dir = ev / "p296_chronology_ohlcv"
    return (
        sorted(p296_dir.glob("????-??-??.csv")),
        read_csv(ev / "p306_chronology_classification.csv"),
        read_csv(ev / "p301_missing_sessions_ledger.csv"),
        json.loads((ev / "p297_pit_gate_v2.json").read_text(encoding="utf-8")),
        json.loads((ev / "p301_session_reconciliation.json").read_text(encoding="utf-8")),
    )


def write_csv(path: Path, fields, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def run(root: Path = ROOT):
    p296_paths, p306_rows, missing_rows, p297, p301 = load_inputs(root)
    if p297.get("expected_open_sessions") != EXPECTED:
        raise ValueError("P297 expected-session denominator changed")
    if p297.get("missing_count") != MISSING or p297.get("extra_count") != EXTRAS:
        raise ValueError("P297 missing/extra counts changed")
    if p301.get("expected_sessions") != EXPECTED or p301.get("missing") != MISSING or p301.get("extra") != EXTRAS:
        raise ValueError("P301 summary denominator changed")

    rows, extra_rows, counts = build_rows(
        p296_paths, p306_rows, missing_rows, p297["extra_recon"],
        expected_sessions=p297["expected_open_sessions"])

    ev = root / "evidence"
    out = ev / OUT.name
    extras_out = ev / EXTRAS_OUT.name
    summary_out = ev / SUMMARY_OUT.name
    write_csv(out, LEDGER_FIELDS, rows)
    write_csv(extras_out, EXTRA_FIELDS, extra_rows)

    input_paths = [
        ev / "p296_chronology_ohlcv_summary.json",
        ev / "p297_pit_gate_v2.json",
        ev / "p301_missing_sessions_ledger.csv",
        ev / "p301_session_reconciliation.json",
        ev / "p306_chronology_classification.csv",
    ]
    summary = {
        "artifact": "P301_COMPLETE_EXPECTED_SESSION_DISPOSITION",
        "generated_from_commit": "64df8c6f5dc46e1542509661175e93cbd574ea3e",
        "input_sha256": {p.name: sha256_file(p) for p in input_paths},
        "counts": counts,
        "set_equation": "2635 tested expected dates + 941 missing reconstruction dates = 3576 expected sessions; 9 extra reconstruction dates are separate",
        "set_basis": "Expected-date set is reconciled from the pinned P296 output date set minus the nine P297 extras, unioned with the pinned P301 941-row missing ledger. This is a denominator reconciliation, not a new independent calendar certification.",
        "constraints": [
            "missing reconstruction output is not interpreted as zero trades or a closed session",
            "P296 chronology classes are preserved without upgrading FILE_ORDER_ONLY or MIXED_ORDER",
            "nine extra reconciliation dates are excluded from the expected-session ledger and retained separately",
            "no OHLCV values are changed, admitted, or promoted",
        ],
        "admitted_records": 0,
        "production_activation": False,
    }
    summary["expected_ledger_sha256"] = sha256_file(out)
    summary["extras_ledger_sha256"] = sha256_file(extras_out)
    summary_out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"counts": counts, "ledger": str(out), "extras": str(extras_out)}, indent=2))


def validate(root: Path = ROOT):
    p296_paths, p306_rows, missing_rows, p297, p301 = load_inputs(root)
    rows, extra_rows, counts = build_rows(
        p296_paths, p306_rows, missing_rows, p297["extra_recon"],
        expected_sessions=p297["expected_open_sessions"])
    ev = root / "evidence"
    actual = read_csv(ev / OUT.name)
    actual_extra = read_csv(ev / EXTRAS_OUT.name)
    if actual != rows:
        raise ValueError("generated expected-session ledger does not match pinned inputs")
    if actual_extra != extra_rows:
        raise ValueError("generated extra-date ledger does not match pinned inputs")
    summary = json.loads((ev / SUMMARY_OUT.name).read_text(encoding="utf-8"))
    if summary.get("counts") != counts or summary.get("admitted_records") != 0:
        raise ValueError("summary counts or admission guard mismatch")
    print(json.dumps({"status": "PASS", "counts": counts}, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("run", "validate"))
    args = parser.parse_args()
    if args.command == "run":
        run()
    else:
        validate()


if __name__ == "__main__":
    main()
