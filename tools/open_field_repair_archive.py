"""Extend the open-field repair proposal to archive-vs-official ATO keys.

The 11-key exception-ledger proposal
(`open_field_repair_proposal_<stamp>`) is joined here with the
ARCHIVE_OPEN_IS_PREV_OFFICIAL_CLOSE verdicts from
official_archive_discrepancy_verdicts: every archive row whose open
equals the official previous-session close gets a proposed repair to
the exchange-reported openPrice, pinned by response sha256.

Research-only: emits PROPOSED_REPAIR_PENDING_RELEASE_GATE rows; nothing
is admitted or modified.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path


def run(root, stamp):
    root = Path(root)
    ev = root / "evidence"
    verdicts_path = ev / f"official_archive_discrepancy_verdicts_{stamp}.csv"
    agree_path = ev / f"official_archive_agreement_{stamp}.csv"
    off_path = ev / f"admission_candidates_nepse_official_{stamp}.csv"

    agree = {}
    with agree_path.open(newline="") as f:
        for r in csv.DictReader(f):
            agree[(r["source_set"], r["symbol"], r["trade_date"],
                   r["price_basis"])] = r

    prov = {}
    with off_path.open(newline="") as f:
        for r in csv.DictReader(f):
            prov[(r["symbol"], r["trade_date"])] = r["provenance_ref"]

    rows = []
    with verdicts_path.open(newline="") as f:
        for v in csv.DictReader(f):
            if v["verdict"] != "ARCHIVE_OPEN_IS_PREV_OFFICIAL_CLOSE":
                continue
            key = (v["source_set"], v["symbol"], v["trade_date"],
                   v["price_basis"])
            a = agree.get(key)
            if not a:
                continue
            rows.append({
                "source_set": v["source_set"], "symbol": v["symbol"],
                "date": v["trade_date"], "price_basis": v["price_basis"],
                "archive_open": a["archive_open"],
                "archive_close": a["archive_close"],
                "official_prev_close": v["official_prev_close"],
                "official_open": a["official_open"],
                "official_close": a["official_close"],
                "proposed_open": a["official_open"],
                "proposed_source":
                    "NEPSE_OFFICIAL_PRICE_VOLUME_HISTORY today-price "
                    "openPrice",
                "response_sha256": (prov.get((v["symbol"],
                                               v["trade_date"])) or ""
                                    ).split(":")[0],
                "status": "PROPOSED_REPAIR_PENDING_RELEASE_GATE",
            })

    out_path = ev / f"open_field_repair_archive_{stamp}.csv"
    fields = list(rows[0].keys()) if rows else [
        "source_set", "symbol", "date", "price_basis", "archive_open",
        "archive_close", "official_prev_close", "official_open",
        "official_close", "proposed_open", "proposed_source",
        "response_sha256", "status"]
    with out_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    from decimal import Decimal
    effective = sum(
        1 for r in rows
        if Decimal(str(r["archive_open"])) != Decimal(str(r["proposed_open"])))
    summary = {
        "kind": "open_field_repair_archive", "stamp": stamp,
        "basis_verdicts": verdicts_path.name,
        "keys": len(rows), "effective_open_changes": effective,
        "no_op_keys": len(rows) - effective,
        "csv": out_path.name,
        "csv_sha256": hashlib.sha256(out_path.read_bytes()).hexdigest(),
        "admitted_records": 0,
        "note": "Archive-scope extension of the 11-key exception-ledger "
                "open repair; PROPOSED only until the release gate.",
    }
    (ev / f"open_field_repair_archive_{stamp}.json").write_text(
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
