"""Build admission candidates from the pinned NEPSE official
today-price capture (scanner repo
`data/evidence/raw/nepse/price-volume-history/2026-11-29/`).

Each response body is SHA-256-pinned in that capture's
`capture-report.json`; every emitted candidate row carries
`source_id=NEPSE_OFFICIAL_PRICE_VOLUME_HISTORY` and a provenance_ref of
`<response_sha256>:<symbol>` so the row is independently re-verifiable.

Candidate schema matches `admission_candidates_<set>_<stamp>.csv` so the
output drops straight into `tools/run_exception_admission.py`'s glob.
Research-only: admission still requires the release gate.
"""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

PV_DIR = (Path(__file__).resolve().parent.parent.parent
          / "nepse-elite-ai-scanner-pro" / "data" / "evidence" / "raw"
          / "nepse" / "price-volume-history" / "2026-11-29")
CAPTURE_REPORT = PV_DIR / "capture-report.json"
OUT_NAME = "admission_candidates_nepse_official_{stamp}.csv"
FIELDS = ["candidate_set", "security_id", "symbol", "trade_date",
          "price_basis", "open", "high", "low", "close", "volume",
          "source_id", "source_record", "captured_at", "available_at",
          "provenance_ref"]
SOURCE_ID = "nepse_official_price_volume_history"
SOURCE_FIELDS = ["symbol", "trade_date", "price_basis", "open", "high",
                 "low", "close", "volume", "provenance_ref"]
PV_CAPTURE_COMMIT = "6aad86389d3fee57af33d38856d314670c0d7b9c"
PV_REPOSITORY = "jaljala044/nepse-elite-ai-scanner-pro"


def run(root, stamp):
    root = Path(root)
    report = json.loads(CAPTURE_REPORT.read_text())
    pinned = {d["business_date"]: d["response_sha256"]
              for d in report.get("day_reports", [])}
    captured = report.get("retrieved_at_utc", "")
    rows_out = []
    source_rows = []
    days = 0
    for path in sorted(PV_DIR.glob("*-response-body.bin")):
        day = path.name[:10]
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        if pinned.get(day) and sha != pinned[day]:
            raise SystemExit(f"hash mismatch for {day}: {sha} != {pinned[day]}")
        doc = json.loads(path.read_text())
        for r in doc.get("content", []):
            sym = (r.get("symbol") or "").strip()
            sid = r.get("securityId")
            if not sym or sid is None:
                continue
            prov = f"{sha}:{sym}"
            o, h, l, c = (r.get("openPrice"), r.get("highPrice"),
                          r.get("lowPrice"), r.get("closePrice"))
            vol = r.get("totalTradedQuantity")
            source_rows.append({
                "symbol": sym, "trade_date": day, "price_basis": "raw",
                "open": o, "high": h, "low": l, "close": c,
                "volume": vol, "provenance_ref": prov,
            })
            rows_out.append({
                "candidate_set": "nepse_official",
                "security_id": sid, "symbol": sym, "trade_date": day,
                "price_basis": "raw",
                "open": o, "high": h, "low": l, "close": c,
                "volume": vol,
                "source_id": SOURCE_ID,
                "source_record": len(source_rows),
                "captured_at": captured, "available_at": captured,
                "provenance_ref": prov,
            })
        days += 1
    ev_dir = root / "evidence"
    out = ev_dir / OUT_NAME.format(stamp=stamp)
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows_out)
    src_path = ev_dir / f"admission_source_nepse_official_{stamp}.csv"
    src_bytes = io.StringIO()
    w = csv.DictWriter(src_bytes, fieldnames=SOURCE_FIELDS)
    w.writeheader()
    w.writerows(source_rows)
    src_path.write_bytes(src_bytes.getvalue().encode())
    src_sha = hashlib.sha256(src_path.read_bytes()).hexdigest()
    src_manifest_path = ev_dir / f"exception_admission_sources_{stamp}.json"
    sources_manifest = (json.loads(src_manifest_path.read_text())
                        if src_manifest_path.is_file() else {})
    sources_manifest[SOURCE_ID] = {
        "local_path": src_path.relative_to(root).as_posix(),
        "sha256": src_sha,
        "commit": PV_CAPTURE_COMMIT,
        "repository": PV_REPOSITORY,
        "source_path": "derived:data/evidence/raw/nepse/"
                       "price-volume-history/2026-11-29/*-response-body.bin",
    }
    src_manifest_path.write_text(json.dumps(sources_manifest, indent=2) + "\n")
    summary = {
        "kind": "nepse_official_candidates", "stamp": stamp,
        "pv_dir": "nepse-elite-ai-scanner-pro/data/evidence/raw/nepse/"
                  "price-volume-history/2026-11-29",
        "capture_window": report.get("window"),
        "days": days, "rows": len(rows_out),
        "csv": out.name,
        "csv_sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
        "source_csv": src_path.name,
        "source_csv_sha256": src_sha,
        "sources_manifest": src_manifest_path.name,
        "admitted_records": 0,
        "note": "NEPSE today-price primary OHLCV for every captured "
                "session; review-only until the release gate approves.",
    }
    (ev_dir /
     f"nepse_official_candidates_{stamp}.json").write_text(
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
