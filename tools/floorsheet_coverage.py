"""Floorsheet coverage analysis: HF floorsheet archive vs session calendar.

Parses data/staging/hf_floorsheet/*.csv.gz (urekmazino69 dataset,
2024-01-02..2026-08-26, per-contract rows) and emits per-day coverage:
distinct symbols, contract count, total amount. Joins against the pinned
session feed to flag verified sessions lacking floorsheet coverage and
floorsheet dates the calendar does not certify. Review-only; admitted=0.
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

FS_DIR = "data/staging/hf_floorsheet"
SESSIONS = "evidence/admission_evidence_sessions_2026-11-29.csv"
OUT_FIELDS = ["date", "fs_contracts", "fs_symbols", "fs_total_amount",
              "calendar_status", "coverage_class"]


def parse_day(path):
    symbols = set()
    contracts = 0
    total_amount = 0.0
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            contracts += 1
            if r.get("stock_symbol"):
                symbols.add(r["stock_symbol"])
            try:
                total_amount += float(r.get("amount") or 0)
            except ValueError:
                pass
    return contracts, len(symbols), round(total_amount, 2)


def run(root, stamp):
    root = Path(root)
    calendar = {}
    for r in csv.DictReader(io.StringIO((root / SESSIONS).read_text(encoding="utf-8-sig"))):
        calendar[r["trade_date"]] = r["status"]

    fs_dir = root / FS_DIR
    files = sorted(fs_dir.glob("*.csv.gz"))
    fs_dates = {}
    skipped = []
    for p in files:
        day = p.name[:10]
        try:
            fs_dates[day] = parse_day(p)
        except (OSError, EOFError, csv.Error):
            skipped.append(day)

    out_rows = []
    classes = Counter()
    for day in sorted(fs_dates):
        contracts, symbols, amount = fs_dates[day]
        status = calendar.get(day, "NOT_IN_CALENDAR")
        if status in ("VERIFIED_OPEN", "VERIFIED_EXCEPTIONAL_OPEN"):
            cls = "FLOORSHEET_COVERS_VERIFIED_OPEN"
        elif status == "PROJECT_ACCEPTED_OPEN":
            cls = "FLOORSHEET_ON_PROJECT_ACCEPTED"
        elif status in ("VERIFIED_CLOSED", "VERIFIED_EXCEPTIONAL_CLOSED"):
            cls = "CONFLICT_FLOORSHEET_VS_CLOSED_REVIEW"
        elif status == "NOT_IN_CALENDAR":
            cls = "FLOORSHEET_NOT_IN_CALENDAR_REVIEW"
        else:
            cls = "UNMAPPED_STATUS_REVIEW"
        classes[cls] += 1
        out_rows.append({"date": day, "fs_contracts": contracts,
                         "fs_symbols": symbols, "fs_total_amount": amount,
                         "calendar_status": status,
                         "coverage_class": cls})

    # verified-open sessions in the floorsheet era with no HF file
    fs_set = set(fs_dates)
    uncovered = [d for d, s in sorted(calendar.items())
                 if s in ("VERIFIED_OPEN", "VERIFIED_EXCEPTIONAL_OPEN",
                          "PROJECT_ACCEPTED_OPEN")
                 and d >= "2024-01-01" and d <= "2026-08-26" and d not in fs_set]

    csv_path = root / f"evidence/hf_floorsheet_coverage_{stamp}.csv"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=OUT_FIELDS)
    w.writeheader()
    w.writerows(out_rows)
    csv_path.write_bytes(buf.getvalue().encode())

    summary = {
        "kind": "hf_floorsheet_coverage",
        "stamp": stamp,
        "source": "huggingface:urekmazino69/Nepse-floorsheet-and-indices floorsheet/",
        "files": len(files), "parsed": len(fs_dates), "skipped": skipped,
        "date_range": [min(fs_dates), max(fs_dates)] if fs_dates else None,
        "classes": dict(classes),
        "verified_sessions_without_hf_floorsheet_2024_01_01_to_2026_08_26": uncovered,
        "uncovered_count": len(uncovered),
        "admitted_records": 0,
        "note": "HF floorsheet rows are per-contract NEPSE floor-sheet records. Coverage class shows agreement with the pinned session calendar; conflicts and uncovered sessions are review items for upstream adjudication.",
    }
    json_path = root / f"evidence/hf_floorsheet_coverage_{stamp}.json"
    json_path.write_text(json.dumps(summary, indent=2) + "\n")
    return {"csv": str(csv_path.relative_to(root)),
            "json": str(json_path.relative_to(root)),
            "parsed": len(fs_dates), "classes": dict(classes),
            "uncovered": len(uncovered)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
