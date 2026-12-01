"""Cross-validate NEPSE official today-price candidates against the
archive candidate sets (Chukul, ShareSansar) on shared business keys.

Emits evidence/official_archive_agreement_<stamp>.csv (one row per
shared key with per-field match flags) and a summary JSON. Research-only:
agreement is evidence, not admission; the release gate still applies.
"""
import argparse
import csv
import glob
import hashlib
import json
from decimal import Decimal
from pathlib import Path

FIELDS = ("open", "high", "low", "close", "volume")


def _rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def run(root, stamp):
    root = Path(root)
    ev = root / "evidence"
    off_path = ev / f"admission_candidates_nepse_official_{stamp}.csv"
    official = {}
    for r in _rows(off_path):
        k = (r["symbol"], r["trade_date"], r["price_basis"])
        official[k] = tuple(Decimal(r[f]) for f in FIELDS)

    out_rows = []
    stats = {"shared_keys": 0, "all_fields_match": 0,
             "any_field_differs": 0, "archive_rows": 0}
    for path in sorted(ev.glob(f"admission_candidates_*_{stamp}.csv")):
        if "nepse_official" in path.name:
            continue
        source_set = path.name[len("admission_candidates_"):-len(f"_{stamp}.csv")]
        for r in _rows(path):
            stats["archive_rows"] += 1
            k = (r["symbol"], r["trade_date"], r["price_basis"])
            if k not in official:
                continue
            try:
                arch = tuple(Decimal(r[f]) for f in FIELDS)
            except Exception:
                continue
            off = official[k]
            stats["shared_keys"] += 1
            match = off == arch
            stats["all_fields_match" if match else "any_field_differs"] += 1
            out_rows.append({
                "source_set": source_set, "symbol": k[0],
                "trade_date": k[1], "price_basis": k[2],
                "all_fields_match": str(match).lower(),
                **{f"official_{f}": str(off[i]) for i, f in enumerate(FIELDS)},
                **{f"archive_{f}": str(arch[i]) for i, f in enumerate(FIELDS)},
            })

    csv_path = ev / f"official_archive_agreement_{stamp}.csv"
    fields = (["source_set", "symbol", "trade_date", "price_basis",
               "all_fields_match"]
              + [f"official_{f}" for f in FIELDS]
              + [f"archive_{f}" for f in FIELDS])
    with csv_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)

    summary = {
        "kind": "official_archive_agreement", "stamp": stamp,
        "official_source": "NEPSE_OFFICIAL_PRICE_VOLUME_HISTORY",
        "official_rows": len(official),
        "archive_rows_scanned": stats["archive_rows"],
        "shared_keys": stats["shared_keys"],
        "all_fields_match": stats["all_fields_match"],
        "any_field_differs": stats["any_field_differs"],
        "csv": csv_path.name,
        "csv_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
        "admitted_records": 0,
        "note": "Numeric Decimal comparison; string formatting differences "
                "(.0 suffixes) do not count as mismatches. Review-only "
                "evidence pending the independent release gate.",
    }
    (ev / f"official_archive_agreement_{stamp}.json").write_text(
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
