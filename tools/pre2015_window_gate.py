#!/usr/bin/env python3
"""Deterministic date-scope gate for the 2011-2014 purge.

Excluded window: 2011-01-01 <= trading_date <= 2014-12-31
(equivalently trading_date < 2015-01-01 and >= 2011-01-01).

Active dataset tiers must not contain records inside the window.
Audit evidence, lifecycle registers, trading-calendar evidence and
historical provenance manifests are reference data and are NOT
scanned by the gate.

Usage:
    python3 tools/pre2015_window_gate.py check [--root .]
        Scan active-tier CSVs; exit 1 if any in-window record found.
    python3 tools/pre2015_window_gate.py check --file PATH
        Check a single file.

Complements tools/p163_legacy_data_quarantine.py (quarantine
executor) and tools/history_boundary.py (builder-side filter):
this gate is the read-side residue detector.
"""
import argparse
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

WINDOW_START = date(2011, 1, 1)
WINDOW_END = date(2014, 12, 31)  # inclusive; supported history starts 2015-01-01

ACTIVE_TIERS = ["verified", "partially_verified", "quarantine", "unverified"]
DATE_COLUMNS = ("trade_date", "date", "trading_date", "session_date")

# Filename fast-path: year-partitioned files wholly inside the window.
_YEAR_RE = re.compile(r"(20(?:11|12|13|14))(?:[-_]|$|\.)")


def in_excluded_window(d: date) -> bool:
    return WINDOW_START <= d <= WINDOW_END


def parse_date(value) -> date | None:
    if value is None:
        return None
    s = str(value).strip()[:10]
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def filename_in_window(path: Path) -> bool:
    """True when the filename itself pins the file to the window."""
    return bool(_YEAR_RE.search(path.name))


def scan_csv(path: Path, max_rows: int | None = None):
    """Yield (row_number, raw_date, parsed_date) for rows with a date col."""
    with open(path, newline="", errors="replace") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            return
        col = next((c for c in DATE_COLUMNS if c in reader.fieldnames), None)
        if col is None:
            return
        for i, row in enumerate(reader, start=2):
            if max_rows and i > max_rows:
                return
            raw = row.get(col)
            yield i, raw, parse_date(raw)


def check_file(path: Path) -> dict:
    """Return residue report for one CSV."""
    report = {"file": str(path), "in_window_rows": 0, "first": None,
              "last": None, "unparseable_dates": 0}
    name_hit = filename_in_window(path)
    for row_no, raw, d in scan_csv(path):
        if d is None:
            report["unparseable_dates"] += 1
            continue
        if in_excluded_window(d):
            report["in_window_rows"] += 1
            report["first"] = report["first"] or str(d)
            report["last"] = str(d)
    report["filename_in_window"] = name_hit
    # A surviving year-partition file named for 2011-2014 is residue even
    # if its rows were filtered, because the partition itself is excluded.
    report["residue"] = report["in_window_rows"] > 0 or name_hit
    return report


def iter_tier_csvs(root: Path):
    for tier in ACTIVE_TIERS:
        d = root / tier
        if d.is_dir():
            yield from sorted(d.rglob("*.csv"))


def cmd_check(root: Path, single: Path | None) -> int:
    files = [single] if single else list(iter_tier_csvs(root))
    bad = []
    for p in files:
        if not p.exists():
            continue
        rep = check_file(p)
        if rep["residue"]:
            bad.append(rep)
            print(f"RESIDUE {rep['in_window_rows']:>7} rows  {p}"
                  f"  [{rep['first']}..{rep['last']}]")
    if bad:
        print(f"\n{len(bad)} file(s) contain 2011-2014 records — FAIL")
        return 1
    print(f"OK: {len(files)} file(s) scanned, zero 2011-2014 records")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--root", default=".")
    c.add_argument("--file", type=Path, default=None)
    args = ap.parse_args()
    if args.cmd == "check":
        return cmd_check(Path(args.root), args.file)
    return 2


if __name__ == "__main__":
    sys.exit(main())
