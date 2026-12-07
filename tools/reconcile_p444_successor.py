"""Attach bounded identity and calendar evidence to the original P4.44 HOLD matrix."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

MATRIX_SHA = "9193f99f1bd2e77949544a87b4c9d15b2c0be3bda81e574849296dff4139f0b8"
G12 = Path("evidence/g12_effective_dated_security_master_2026-12-04.csv")
P131 = Path("evidence/p131_lifecycle_first_trade_sweep_2026-11-30/symbol_level_first_trade_sweep.csv")
PINS = {
    "matrix": MATRIX_SHA,
    "g12": "b494ce2795bec026a3922b0d4099c6ccb7b786be8ea7c82d4fe439efaa329daa",
    "p131": "cfba6da28a8558a43a3aca0264e0683e8b601557ea071893e56ee05481a65ffa",
    "calendar": "d87de76c8ac0118e09a96d7b247330a320f4cfbd4854b32e62fe2309a9ceba50",
}
BASELINE = "49b9e8bf41611386372569fa4f5df5d51050f506"
CALENDAR_REVISION = "5d8ef37375b1cf10005c7db2fe6b23fbb39a8873"
HOLD = "HOLD_UNKNOWN_NO_INFERENCE"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def text_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def csv_rows(raw):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    fields = reader.fieldnames
    if not fields or len(set(fields)) != len(fields):
        raise ValueError("Missing or repeated CSV column")
    rows = list(reader)
    if any(None in row or None in row.values() for row in rows):
        raise ValueError("Malformed CSV row")
    return rows


def iso_day(day):
    if date.fromisoformat(day).isoformat() != day:
        raise ValueError(f"Non-canonical date: {day!r}")
    return day


def evidence_indexes(master, sweep, calendar):
    # Match the Agent 2 interval rule: inclusive boundaries, exact ticker,
    # no start means no active interval, overlapping intervals stay ambiguous.
    by_symbol, by_identity, by_session = (defaultdict(list) for _ in range(3))
    for row in master:
        start, end = row["effective_from"], row["effective_to"]
        if start:
            iso_day(start)
        if end:
            iso_day(end)
        if start and end and start > end:
            raise ValueError("Reversed G12 interval")
        by_symbol[row["symbol"]].append(row)
    for row in sweep:
        by_identity[(row["symbol"], row["security_id"])].append(row)
    for row in calendar:
        by_session[iso_day(row["date"])].append(row)
    return by_symbol, by_identity, by_session


def reconcile_endpoint(source, indexes):
    by_symbol, by_identity, by_session = indexes
    symbol, day, reported = source["symbol"], source["date"], source["reported_snapshot_id"]
    candidates = by_symbol.get(symbol, [])
    active = [m for m in candidates if m["effective_from"] and m["effective_from"] <= day
              and (not m["effective_to"] or day <= m["effective_to"])]
    ids = {m["security_id"] for m in active if m["security_id"]}
    if len(active) > 1:
        identity = "AMBIGUOUS_OR_OVERLAPPING_INTERVAL"
    elif ids and reported and reported not in ids:
        identity = "CONFLICTING_SECURITY_ID"
    elif ids == {reported} and reported:
        identity = "EXISTING_INTERVAL_MATCH_REVIEW"
    elif ids:
        identity = "EFFECTIVE_INTERVAL_CANDIDATE_REVIEW"
    else:
        identity = "OUTSIDE_OR_UNDEFINED_VALIDITY" if candidates else "SYMBOL_NOT_IN_MASTER"
    references = [r for sid in sorted(ids | ({reported} if reported else set()))
                  for r in by_identity.get((symbol, sid), [])]
    # An observed candidate date or listing date is never a verified execution.
    execution = [r for r in references if identity == "EXISTING_INTERVAL_MATCH_REVIEW"
                 and active[0]["instrument_class"].upper() == "EQUITY"
                 and r["security_id"] == reported and r["verified_first_execution_eligible"] == "True"
                 and r["independently_established_first_executed_trade_date"] == day
                 and r["session_verified_open"] == "True"
                 and r["contract_validation"] == "PASS"
                 and r["contracts"].isdigit() and int(r["contracts"]) > 0
                 and re.fullmatch("[0-9a-f]{64}", r["floorsheet_sha256"])]
    sessions = by_session.get(day, [])
    closed = [r for r in sessions if r["status"] == "verified_closed"
              and r["scope"] == "all_securities" and r["source_id"]
              and r["evidence_uri"] and r["source_record"]]
    if (closed or source["original_session_status"] == "MARKET_CLOSED_ALL_SECURITIES") and (
            execution or any(r["status"].startswith("verified_open") for r in sessions)):
        session = "CONFLICTING_OPEN_AND_CLOSED_EVIDENCE"
    elif closed:
        session = "PINNED_MARKET_CLOSED_ALL_SECURITIES"
    elif execution:
        session = "DATE_MATCHED_P131_EXECUTION_REVIEW"
    else:
        session = "UNKNOWN_NO_PINNED_ENDPOINT_EVIDENCE"
    return dict(source, identity_review=identity, active_candidate_ids=";".join(sorted(ids)),
                g12_evidence=text_json(candidates), p131_evidence=text_json(references),
                p131_date_matched_evidence=text_json(execution),
                calendar_review=session, calendar_evidence=text_json(sessions),
                disposition=HOLD, promotion_allowed="false", admitted_records=0)


def reconcile(matrix, master, sweep, calendar, expected=(34099, 23377)):
    indexes = evidence_indexes(master, sweep, calendar)
    endpoints, observations, pairs = {}, {}, {}
    for row in matrix:
        pid, path, blob, symbol = (row[k] for k in ("pair_id", "source_path", "source_blob_sha", "symbol"))
        source_rows = [row[f"{side}_source_row"] for side in ("previous", "current")]
        if (not path or not symbol or not re.fullmatch("[0-9a-f]{40}", blob)
                or any(not re.fullmatch("[1-9][0-9]*", n) for n in source_rows)
                or pid != f"{path}#{source_rows[0]}->{source_rows[1]}" or pid in pairs
                or row["previous_date"] >= row["current_date"]
                or row["disposition"] != HOLD or row["promotion_allowed"] != "false"
                or row["source_pair_tuple_equal"] != "true"):
            raise ValueError(f"Invalid or duplicate original pair: {pid!r}")
        pair = dict(row)
        for side in ("previous", "current"):
            day, line = iso_day(row[f"{side}_date"]), row[f"{side}_source_row"]
            endpoint_id = f"{path}#{line}"
            payload = dict(endpoint_id=endpoint_id, symbol=symbol, date=day,
                           source_path=path, source_blob_sha=blob, source_row=line,
                           original_identity_scope=row["identity_scope"],
                           original_historical_id=row["historical_stable_id"],
                           reported_snapshot_id=row["current_snapshot_security_id"],
                           original_session_status=row[f"{side}_session_status"],
                           original_market_sources=row[f"{side}_market_sources"])
            if endpoints.setdefault(endpoint_id, payload) != payload:
                raise ValueError(f"Conflicting endpoint provenance: {endpoint_id}")
            if observations.setdefault((symbol, day), endpoint_id) != endpoint_id:
                raise ValueError(f"Non-bijective symbol/date mapping: {symbol} {day}")
            pair[f"{side}_endpoint_id"] = endpoint_id
        pair["admitted_records"] = 0
        pairs[pid] = pair
    if (len(endpoints), len(pairs)) != expected:
        raise ValueError(f"Unexpected endpoint/pair counts: {len(endpoints)}, {len(pairs)}")
    reviewed = {k: reconcile_endpoint(v, indexes) for k, v in endpoints.items()}
    for pair in pairs.values():
        for side in ("previous", "current"):
            row = reviewed[pair[f"{side}_endpoint_id"]]
            for field in ("identity_review", "calendar_review"):
                pair[f"{side}_{field}"] = row[field]
    return list(reviewed.values()), list(pairs.values())


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run(matrix, calendar, output):
    if output.exists():
        raise FileExistsError(output)
    raw = {
        "matrix": gzip.decompress(matrix.read_bytes()) if matrix.suffix == ".gz" else matrix.read_bytes(),
        "g12": G12.read_bytes(), "p131": P131.read_bytes(), "calendar": calendar.read_bytes(),
    }
    for key, payload in raw.items():
        if sha(payload) != PINS[key]:
            raise ValueError(f"SHA-256 mismatch: {key}")
    endpoints, pairs = reconcile(*(csv_rows(raw[name]) for name in ("matrix", "g12", "p131", "calendar")))
    with TemporaryDirectory(prefix=".p444-", dir=output.parent) as scratch:
        work = Path(scratch) / "result"
        work.mkdir()
        paths = (work / "endpoint_dispositions.csv", work / "pair_dispositions.csv")
        for path, rows in zip(paths, (endpoints, pairs)):
            write_csv(path, rows)
        manifest = {
            "baseline": BASELINE, "calendar_revision": CALENDAR_REVISION,
            "inputs": {key: {"sha256": sha(payload), "bytes": len(payload)}
                       for key, payload in raw.items()},
            "outputs": {p.name: {"sha256": sha(p.read_bytes()), "bytes": p.stat().st_size,
                                 "rows": len(rows)} for p, rows in zip(paths, (endpoints, pairs))},
            "identity_review": dict(Counter(r["identity_review"] for r in endpoints)),
            "calendar_review": dict(Counter(r["calendar_review"] for r in endpoints)),
            "production": "HOLD", "ai_buy": "DISABLED", "admitted_records": 0,
        }
        (work / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n",
                                            encoding="utf-8")
        # mkdir reserves the requested destination and rejects concurrent writers.
        output.mkdir()
        work.rename(output)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("matrix", "calendar", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.matrix, args.calendar, args.output), sort_keys=True))


if __name__ == "__main__":
    main()
