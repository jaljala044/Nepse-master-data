"""Build a SHA-256 manifest for the staged NEPSE historical floorsheet
archive (data/staging/nepse_historical_floorsheet/<year>/<date>_floorsheet.csv,
extracted from the pinned 'NEPSE Historical Floorsheet.zip').

Emits evidence/historical_floorsheet_manifest_<stamp>.csv with one row
per session file (trade_date, path, sha256, bytes, row_count) plus a
summary JSON quantifying coverage against the certified session
calendar inside the required ~10-year window (>= 2016-11-29).

Research-only inventory; nothing is admitted.
"""
import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

WINDOW_START = "2016-11-29"
SRC_DIR = Path("data/staging/nepse_historical_floorsheet")
SESSIONS_CSV = Path("evidence/admission_evidence_sessions_2026-11-29.csv")


def run(root, stamp):
    root = Path(root)
    src = root / SRC_DIR
    sessions = set()
    if SESSIONS_CSV.is_file():
        with (root / SESSIONS_CSV).open(newline="") as f:
            for r in csv.DictReader(f):
                if r.get("status") == "VERIFIED_OPEN":
                    sessions.add(r["trade_date"])

    rows = []
    for path in sorted(src.glob("*/*_floorsheet.csv")):
        m = re.search(r"(\d{4})_(\d{2})_(\d{2})_floorsheet\.csv$",
                      path.name)
        if not m:
            continue
        day = "-".join(m.groups())
        data = path.read_bytes()
        rows.append({
            "trade_date": day,
            "path": path.relative_to(root).as_posix(),
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "row_count": max(data.count(b"\n") - 1, 0),
        })

    in_window = [r for r in rows if r["trade_date"] >= WINDOW_START]
    covered = {r["trade_date"] for r in rows}
    window_sessions = {d for d in sessions if d >= WINDOW_START}
    overlap = covered & window_sessions

    out_csv = root / "evidence" / f"historical_floorsheet_manifest_{stamp}.csv"
    with out_csv.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows
                           else ["trade_date", "path", "sha256", "bytes",
                                 "row_count"])
        w.writeheader()
        w.writerows(rows)

    summary = {
        "kind": "historical_floorsheet_manifest", "stamp": stamp,
        "source_zip": "NEPSE Historical Floorsheet.zip (Desktop "
                      "Nepse-master-data, unstaged upstream)",
        "session_files": len(rows),
        "date_range": [rows[0]["trade_date"], rows[-1]["trade_date"]]
                      if rows else None,
        "window_start": WINDOW_START,
        "files_in_window": len(in_window),
        "certified_sessions_in_window": len(window_sessions),
        "window_sessions_with_floorsheet": len(overlap),
        "csv": out_csv.name,
        "csv_sha256": hashlib.sha256(out_csv.read_bytes()).hexdigest(),
        "admitted_records": 0,
        "note": "Inventory only; floorsheet rows are transaction-level "
                "evidence pending source registration and review.",
    }
    (root / "evidence" /
     f"historical_floorsheet_manifest_{stamp}.json").write_text(
        json.dumps(summary, indent=2) + "\n")
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
