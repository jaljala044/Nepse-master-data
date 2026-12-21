"""Emit cross-source history keys from official<->archive agreement.

`evidence/official_archive_agreement_<stamp>.csv` field-compares the
NEPSE official today-price feed against the Chukul/ShareSansar archives
on shared business keys. Rows with `all_fields_match=true` are exact
five-field agreements — the strongest corroboration available — and are
emitted in the `cross_source_keys` schema so
`tools/run_exception_admission.py` can count them toward Tier B.

The official row is itself one side of the agreement; the surviving
candidate on each shared key IS the official row (archive rows are
superseded upstream in the runner), so these keys validate the official
records against independent archives. Review-only; admitted stays 0.
"""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

AGREEMENT = "evidence/official_archive_agreement_{stamp}.csv"
KEY_FIELDS = ["symbol", "date", "archive_all_ohlc_match",
              "ledger_open", "ledger_high", "ledger_low", "ledger_close"]


def run(root, stamp):
    root = Path(root)
    src = root / AGREEMENT.format(stamp=stamp)
    rows = list(csv.DictReader(
        io.StringIO(src.read_text(encoding="utf-8-sig"))))
    keys = []
    seen = set()
    for r in rows:
        if r.get("all_fields_match") != "true":
            continue
        k = (r["symbol"], r["trade_date"])
        if k in seen:
            continue
        seen.add(k)
        keys.append({
            "symbol": r["symbol"], "date": r["trade_date"],
            "archive_all_ohlc_match": "true",
            "ledger_open": r["official_open"],
            "ledger_high": r["official_high"],
            "ledger_low": r["official_low"],
            "ledger_close": r["official_close"],
        })
    keys.sort(key=lambda r: (r["date"], r["symbol"]))

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=KEY_FIELDS)
    w.writeheader()
    w.writerows(keys)
    data = buf.getvalue().encode()
    out = root / f"evidence/official_archive_history_keys_{stamp}.csv"
    out.write_bytes(data)

    summary = {
        "kind": "official_archive_history_keys", "stamp": stamp,
        "input": AGREEMENT.format(stamp=stamp),
        "agreement_rows": len(rows), "keys": len(keys),
        "csv": out.name, "csv_sha256": hashlib.sha256(data).hexdigest(),
        "admitted_records": 0,
        "note": "Exact official<->archive OHLC agreements eligible for "
                "Tier B cross-source validation of the official rows.",
    }
    sum_path = root / f"evidence/official_archive_history_keys_{stamp}.json"
    sum_path.write_text(json.dumps(summary, indent=2) + "\n")
    return {"csv": str(out.relative_to(root)), "keys": len(keys)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
