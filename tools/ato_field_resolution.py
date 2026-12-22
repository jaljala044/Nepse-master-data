"""ATO field-level resolution pass over the OHLCV exception ledger.

Applies nepse_ato_semantics.classify_open to each ledger key using the
ledger's own previous_observed_close and ato_status fields. This is a
field-level review artifact only: every classification keeps
release_allowed=False and no record is admitted or promoted. Keys whose
ato_status is UNKNOWN cannot be resolved without dated ATO execution
evidence (floorsheet/broker records); they remain REVIEW_REQUIRED or
PREVIOUS_CLOSE_OR_NO_ATO_UNRESOLVED.
"""
import argparse
import csv
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nepse_ato_semantics import classify_open

LEDGER = "evidence/ohlcv_exception_recovery_ledger_2026-11-28.csv"
FIELDS = ["symbol", "date", "open", "high", "low", "close",
          "previous_observed_close", "ato_status", "classification",
          "ohlc_geometry_exception", "release_allowed"]


def run(root, stamp):
    root = Path(root)
    ledger_path = root / LEDGER
    raw = ledger_path.read_bytes()
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    out_rows = []
    errors = 0
    for r in rows:
        try:
            result = classify_open(
                r["open"], r["previous_observed_close"] or "0",
                r["high"], r["low"], r["close"], r["ato_status"])
        except (ValueError, ArithmeticError):
            errors += 1
            result = {"classification": "CLASSIFIER_ERROR",
                      "ohlc_geometry_exception": True, "release_allowed": False}
        out_rows.append({
            "symbol": r["symbol"], "date": r["date"],
            "open": r["open"], "high": r["high"], "low": r["low"],
            "close": r["close"],
            "previous_observed_close": r["previous_observed_close"],
            "ato_status": r["ato_status"],
            "classification": result["classification"],
            "ohlc_geometry_exception": result["ohlc_geometry_exception"],
            "release_allowed": result["release_allowed"],
        })

    out_path = root / f"evidence/ato_field_resolution_{stamp}.csv"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS)
    w.writeheader()
    w.writerows(out_rows)
    data = buf.getvalue().encode()
    out_path.write_bytes(data)

    summary = {
        "kind": "ato_field_resolution",
        "generated_for_stamp": stamp,
        "ledger": LEDGER,
        "ledger_sha256": hashlib.sha256(raw).hexdigest(),
        "rows": len(out_rows),
        "classifier_errors": errors,
        "classifications": dict(Counter(r["classification"] for r in out_rows)),
        "release_allowed_true": sum(1 for r in out_rows if r["release_allowed"]),
        "admitted_records": 0,
        "note": "Field-level review only; release_allowed is always False. UNKNOWN ato_status keys need dated ATO execution evidence before any field can be certified.",
    }
    sum_path = root / f"evidence/ato_field_resolution_{stamp}.json"
    sum_path.write_text(json.dumps(summary, indent=2) + "\n")
    return {"csv": str(out_path.relative_to(root)), "summary": str(sum_path.relative_to(root)),
            "rows": len(out_rows), "classifications": summary["classifications"]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
