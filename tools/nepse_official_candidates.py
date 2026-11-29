"""Build admission candidates + source extract from the pinned NEPSE
official today-price captures (scanner repo
`data/evidence/raw/nepse/price-volume-history/<capture-dir>/`, including
scheduled `daily-*` increment dirs).

Each response body is SHA-256-pinned in that capture's
`capture-report.json`; every emitted row carries a provenance_ref of
`<response_sha256>:<symbol>` so it is independently re-verifiable.

Outputs (all under evidence/):
- `admission_source_nepse_official_<stamp>.csv` — canonical source
  extract; `source_record` in candidates indexes this file 1-based, in
  the exact row order emitted here.
- `admission_candidates_nepse_official_<stamp>.csv` — candidate rows in
  the `admission_candidates_<set>_<stamp>.csv` schema consumed by
  `tools/run_exception_admission.py`.
- `admission_sources_extra_nepse_official_<stamp>.json` — sources
  manifest fragment merged by `run_exception_admission.py`.

Research-only: admission still requires the release gate.
"""
import argparse
import csv
import hashlib
import json
import subprocess
from pathlib import Path

PV_DIR = (Path(__file__).resolve().parent.parent.parent
          / "nepse-elite-ai-scanner-pro" / "data" / "evidence" / "raw"
          / "nepse" / "price-volume-history" / "2026-11-29")
PV_ROOT = PV_DIR.parent


def _capture_report(capture_dir):
    path = capture_dir / "capture-report.json"
    return json.loads(path.read_text()) if path.is_file() else {}
SOURCE_FIELDS = ["symbol", "trade_date", "price_basis", "open", "high",
                 "low", "close", "volume", "provenance_ref"]
CAND_FIELDS = ["candidate_set", "security_id", "symbol", "trade_date",
               "price_basis", "open", "high", "low", "close", "volume",
               "source_id", "source_record", "captured_at", "available_at",
               "provenance_ref"]
SOURCE_KEY = "nepse_official_price_volume_history_2026-11-29"
SOURCE_ID = "nepse_official_price_volume_history"


def _upstream_commit():
    try:
        return subprocess.run(
            ["git", "-C", str(PV_DIR.parents[5]), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return ""


def run(root, stamp):
    root = Path(root)
    src_rows, cand_rows = [], []
    days = 0
    seen_bodies = set()
    windows = []
    reports = {}
    for path in sorted(PV_ROOT.glob("*/*-response-body.bin")):
        capture_dir = path.parent
        if capture_dir not in reports:
            reports[capture_dir] = _capture_report(capture_dir)
        report = reports[capture_dir]
        pinned = {d["business_date"]: d["response_sha256"]
                  for d in report.get("day_reports", [])}
        captured = report.get("retrieved_at_utc", "")
        day = path.name[:10]
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        if (day, sha) in seen_bodies:
            continue
        seen_bodies.add((day, sha))
        if pinned.get(day) and sha != pinned[day]:
            raise SystemExit(f"hash mismatch for {day}: {sha} != {pinned[day]}")
        windows.append(day)
        doc = json.loads(path.read_text())
        for r in doc.get("content", []):
            sym = (r.get("symbol") or "").strip()
            sid = r.get("securityId")
            if not sym or sid is None:
                continue
            prov = f"{sha}:{sym}"
            src_rows.append({
                "symbol": sym, "trade_date": day, "price_basis": "raw",
                "open": r.get("openPrice"), "high": r.get("highPrice"),
                "low": r.get("lowPrice"), "close": r.get("closePrice"),
                "volume": r.get("totalTradedQuantity"),
                "provenance_ref": prov,
            })
            cand_rows.append({
                "candidate_set": "nepse_official",
                "security_id": sid, "symbol": sym, "trade_date": day,
                "price_basis": "raw",
                "open": r.get("openPrice"), "high": r.get("highPrice"),
                "low": r.get("lowPrice"), "close": r.get("closePrice"),
                "volume": r.get("totalTradedQuantity"),
                "source_id": SOURCE_ID,
                "source_record": len(src_rows),
                "captured_at": captured, "available_at": captured,
                "provenance_ref": prov,
            })
        days += 1

    src_path = root / "evidence" / f"admission_source_nepse_official_{stamp}.csv"
    with src_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=SOURCE_FIELDS)
        w.writeheader(); w.writerows(src_rows)
    src_sha = hashlib.sha256(src_path.read_bytes()).hexdigest()

    cand_path = root / "evidence" / f"admission_candidates_nepse_official_{stamp}.csv"
    with cand_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAND_FIELDS)
        w.writeheader(); w.writerows(cand_rows)
    cand_sha = hashlib.sha256(cand_path.read_bytes()).hexdigest()

    commit = _upstream_commit()
    frag = {SOURCE_KEY: {
        "local_path": src_path.relative_to(root).as_posix(),
        "sha256": src_sha,
        "commit": commit,
        "repository": "jaljala044/nepse-elite-ai-scanner-pro",
        "source_path": ("raw:data/evidence/raw/nepse/price-volume-history/"
                        "*/*-response-body.bin"),
    }}
    frag_path = root / "evidence" / f"admission_sources_extra_nepse_official_{stamp}.json"
    frag_path.write_text(json.dumps(frag, indent=2) + "\n")

    summary = {
        "kind": "nepse_official_candidates", "stamp": stamp,
        "capture_window": {"start": min(windows) if windows else None,
                           "end": max(windows) if windows else None,
                           "capture_dirs": len(reports)},
        "upstream_commit": commit,
        "days": days, "rows": len(cand_rows),
        "source_csv": src_path.name, "source_csv_sha256": src_sha,
        "candidates_csv": cand_path.name, "candidates_csv_sha256": cand_sha,
        "sources_fragment": frag_path.name,
        "admitted_records": 0,
        "note": "NEPSE today-price primary OHLCV for every captured "
                "session; review-only until the release gate approves.",
    }
    (root / "evidence" / f"nepse_official_candidates_{stamp}.json").write_text(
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
