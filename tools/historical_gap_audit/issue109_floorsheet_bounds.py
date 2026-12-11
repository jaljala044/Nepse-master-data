"""Derive OHLCV bounds and turnover from original floorsheet transactions.

Phase 5 residual recovery: for identities that had no importer-mappable
source fields (``excluded_keys.csv``), aggregate the pinned staging
floorsheet for each trade date and emit ``nepse-turnover-input/v1``
``floorsheet`` sources plus a reconciliation report.  Transaction-level
floorsheets are independent evidence; every emitted row is internally
consistent (turnover = sum(amount), volume = sum(quantity),
low/high = min/max(rate)).  Nothing is admitted: ``admitted_records=0``.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

try:
    from . import issue109_mapping as im
except ImportError:
    import issue109_mapping as im

SOURCE_KIND = "floorsheet"
DATE_FILE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})_floorsheet\.csv$")


def sha256_file(path: Path) -> str:
    return im.sha256_file(path)


def _dec(value) -> Decimal | None:
    try:
        n = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return n if n.is_finite() else None


def aggregate_floorsheet(path: Path) -> dict[str, dict]:
    """Return {symbol: {volume, turnover, low, high, n_trades}} for one file."""
    out: dict[str, dict] = {}
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fields = {f.strip().lower(): f for f in (reader.fieldnames or [])}
        need = {"symbol", "quantity", "rate", "amount"}
        if not need <= set(fields):
            raise ValueError(f"{path.name}: missing columns {need - set(fields)}")
        sym_f, qty_f, rate_f, amt_f = (fields[k] for k in
                                     ("symbol", "quantity", "rate", "amount"))
        for row in reader:
            symbol = (row.get(sym_f) or "").strip()
            qty, rate, amount = (_dec(row.get(qty_f)), _dec(row.get(rate_f)),
                                 _dec(row.get(amt_f)))
            if not symbol or qty is None or rate is None or amount is None:
                continue
            if qty <= 0 or rate <= 0 or amount < 0:
                continue
            agg = out.setdefault(symbol, {"volume": Decimal(0), "turnover": Decimal(0),
                                          "low": None, "high": None, "n_trades": 0})
            agg["volume"] += qty
            agg["turnover"] += amount
            agg["low"] = rate if agg["low"] is None else min(agg["low"], rate)
            agg["high"] = rate if agg["high"] is None else max(agg["high"], rate)
            agg["n_trades"] += 1
    return out


def extract(keys_csv: Path, keys_sha256: str, staging: Path, outdir: Path,
            claims_csv: Path | None = None, claims_sha256: str | None = None,
            cohort_of: dict | None = None) -> dict:
    """Aggregate floorsheets for every (symbol, trade_date) in keys_csv."""
    key_rows = im.read_verified(keys_csv, keys_sha256)
    targets: dict[str, set[str]] = defaultdict(set)
    wanted = {}
    for row in key_rows:
        k = im.key_of(row)
        targets[k[2]].add(k[0])
        wanted[k] = row

    claims = {}
    if claims_csv is not None:
        for row in im.read_verified(claims_csv, claims_sha256 or ""):
            claims[im.key_of(row)] = row

    outdir.mkdir(parents=True, exist_ok=False)
    observations = []
    missing_files = []
    for trade_date in sorted(targets):
        year = trade_date[:4]
        stem = trade_date.replace("-", "_")
        path = staging / year / f"{stem}_floorsheet.csv"
        if not path.is_file():
            missing_files.append(trade_date)
            continue
        digest = sha256_file(path)
        try:
            agg = aggregate_floorsheet(path)
        except ValueError as exc:
            missing_files.append(f"{trade_date}:{exc}")
            continue
        for symbol in sorted(targets[trade_date]):
            matches = [k for k in wanted
                       if k[0] == symbol and k[2] == trade_date]
            for k in matches:
                a = agg.get(symbol)
                claim = claims.get(k, {})
                if a is None:
                    observations.append({
                        "symbol": k[0], "security_id": k[1], "trade_date": k[2],
                        "status": "NO_FLOORSHEET_SYMBOL", "source_file": path.name,
                        "source_sha256": digest})
                    continue
                volume = a["volume"]
                turnover = a["turnover"]
                usable = (volume == volume.to_integral_value() and volume > 0
                          and turnover > 0 and a["low"] is not None
                          and a["high"] is not None and a["low"] <= a["high"])
                candidate = _dec(claim.get("original_candidate_turnover"))
                verdict = "NO_CLAIM"
                if candidate is not None and candidate > 0:
                    verdict = "TURNOVER_MATCH" if candidate == turnover else "TURNOVER_CONFLICT"
                observations.append({
                    "symbol": k[0], "security_id": k[1], "trade_date": k[2],
                    "status": "DERIVED" if usable else "DERIVED_INVALID",
                    "turnover": format(turnover.normalize(), "f"),
                    "volume": format(volume.normalize(), "f"),
                    "low": format(a["low"].normalize(), "f"),
                    "high": format(a["high"].normalize(), "f"),
                    "n_trades": a["n_trades"],
                    "claim_turnover": claim.get("original_candidate_turnover", ""),
                    "claim_local": claim.get("local_turnover", ""),
                    "claim_reconstructed": claim.get("reconstructed_turnover", ""),
                    "claim_status": claim.get("consolidated_status", ""),
                    "claim_verdict": verdict,
                    "source_file": str(path), "source_sha256": digest,
                })

    fields = ["symbol", "security_id", "trade_date", "status", "turnover", "volume",
              "low", "high", "n_trades", "claim_turnover", "claim_local",
              "claim_reconstructed", "claim_status", "claim_verdict",
              "source_file", "source_sha256"]
    with (outdir / "floorsheet_observations.csv").open("w", newline="",
                                                    encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in sorted(observations, key=lambda r: (r["trade_date"], r["symbol"], r["security_id"])):
            writer.writerow({f: row.get(f, "") for f in fields})

    # Importer sources: one file per cohort, only fully usable derivations.
    sources = []
    by_cohort = defaultdict(list)
    for row in observations:
        if row["status"] != "DERIVED":
            continue
        k = (row["symbol"], row["security_id"], row["trade_date"])
        cohort = (cohort_of or {}).get(k, "residual")
        by_cohort[cohort].append({
            "symbol": k[0], "security_id": k[1], "trade_date": k[2],
            "amount": row["turnover"], "low": row["low"],
            "high": row["high"], "volume": row["volume"],
        })
    manifest_sources = []
    for cohort, rows in sorted(by_cohort.items()):
        rows.sort(key=lambda r: (r["symbol"], r["security_id"], r["trade_date"]))
        name = f"floorsheet_bounds_{cohort}.csv"
        with (outdir / name).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=im.OUT_FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        digest = sha256_file(outdir / name)
        manifest_sources.append({
            "id": f"issue109-floorsheet-bounds-{cohort}-20261211",
            "path": name, "sha256": digest, "rows": len(rows),
            "columns": {f: f for f in im.OUT_FIELDS},
            "lineage": "nepse_historical_floorsheet_staging_transactions",
            "basis": "RAW_UNADJUSTED", "coverage": "partial",
            "kind": SOURCE_KIND, "cohort": cohort, "revision": "none",
        })

    manifest = {"schema": im.SCHEMA_MANIFEST, "sources": manifest_sources}
    (outdir / "floorsheet_bounds_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    status_counts = Counter(r["status"] for r in observations)
    verdict_counts = Counter(r["claim_verdict"] for r in observations
                             if r.get("claim_verdict"))
    report = {
        "schema": "issue109-floorsheet-bounds/v1",
        "admitted_records": 0, "admitted": 0, "certified": 0,
        "production": "HOLD", "ai_buy": "DISABLED",
        "target_keys": len(wanted), "dates_processed":
            len(set(k[2] for k in wanted) - set(missing_files)),
        "missing_date_files": sorted(m for m in missing_files
                                     if isinstance(m, str) and len(m) == 10),
        "unparseable_files": [m for m in missing_files
                              if not (isinstance(m, str) and len(m) == 10)],
        "status_counts": dict(sorted(status_counts.items())),
        "claim_verdict_counts": dict(sorted(verdict_counts.items())),
        "emitted_rows": sum(len(v) for v in by_cohort.values()),
        "emitted_keys": len({(r["symbol"], r["security_id"], r["trade_date"])
                             for rows in by_cohort.values() for r in rows}),
        "input_sha256": {"keys": keys_sha256},
    }
    (outdir / "floorsheet_bounds_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report
