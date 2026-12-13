"""Read-only T04 conflict triage of the pinned physical review snapshot."""
import argparse
import csv
import hashlib
import io
import json
import tempfile
from collections import Counter
from decimal import Decimal
from pathlib import Path
from .final_t04_snapshot import key

PIN = "412068ec77a0415bf79e959c9817458adb294b4b035c926d5f6b3c12676dae7c"
LEDGER = 211311
FLAGS = 4967

def amount(value):
    n = Decimal(str(value))
    if not n.is_finite() or n < 0:
        raise ValueError("invalid turnover")
    return n

def classify(row):
    observations = json.loads(row["t04_candidate_observations_json"])
    owner = json.loads(row["t04_owner_closure_json"] or "null")
    tape = json.loads(row["t04_tape_review_json"] or "null")
    states = set()
    lineages = set()
    for o in observations:
        if key(o) != key(row) or o.get("certified") is not False or o.get("admitted") is not False:
            raise ValueError("invalid observation identity or scope")
        state = o["candidate_state"]
        if state not in {"OWNER_NO_TRADE_ASSERTION", "OBSERVED_AMOUNT"}:
            raise ValueError("unknown observation state")
        n = amount(o["amount_npr"])
        if (state == "OWNER_NO_TRADE_ASSERTION") != (n == 0):
            raise ValueError("inconsistent observation state")
        states.add((state, n))
        lineages.add(o["lineage"])
    if tape:
        if key({**tape, "trade_date": tape["trading_date"]}) != key(row):
            raise ValueError("tape identity mismatch")
        states.add(("OBSERVED_AMOUNT", amount(tape["turnover_npr"])))
    if owner:
        if key(owner) != key(row) or owner["collection_status"] != "CLOSED_OWNER_ACCEPTED":
            raise ValueError("owner identity or closure mismatch")
        states.add(("OBSERVED_AMOUNT", amount(owner["observed_turnover_npr"])))
    amounts = {n for s,n in states if s == "OBSERVED_AMOUNT"}
    no_trade = any(s == "OWNER_NO_TRADE_ASSERTION" for s,n in states)
    if owner and owner["technical_status"] == "NO_TRADE_CONFLICT_PRESERVED":
        category = "OWNER_CLOSED_SEGMENT_CONFLICT"
    elif owner and owner.get("owner_accepted_turnover_npr") is not None:
        category = "OWNER_ACCEPTED_SCOPE_PRESERVED"
    elif no_trade and amounts:
        category = "NO_TRADE_AMOUNT_CONFLICT"
    elif no_trade:
        category = "NO_TRADE_ASSERTION_REVIEW"
    elif len(amounts) > 1:
        category = "DISTINCT_AMOUNT_CONFLICT"
    elif row["turnover_recovery_cohort"] == "ROUNDING_VARIANCE_REVIEW":
        category = "BASELINE_ROUNDING_REVIEW"
    elif row["turnover_recovery_cohort"] == "FLOORSHEET_CONFLICT_REVIEW":
        category = "BASELINE_FLOORSHEET_REVIEW"
    elif row["turnover_recovery_cohort"] == "MULTI_SOURCE_CONFLICT_REVIEW":
        category = "BASELINE_MULTI_SOURCE_REVIEW"
    else:
        category = "OTHER_FLAG_REVIEW"
    return {"symbol": key(row)[0], "security_id": key(row)[1], "trade_date": key(row)[2],
            "category": category, "distinct_amounts_npr": "|".join(str(n) for n in sorted(amounts)),
            "candidate_lineage_count": len(lineages), "observation_count": len(observations),
            "baseline_cohort": row["turnover_recovery_cohort"],
            "baseline_candidate_value": row["turnover_candidate_value"],
            "baseline_source_detail": row["turnover_source_detail"],
            "candidate_observations_json": row["t04_candidate_observations_json"],
            "owner_closure_json": row["t04_owner_closure_json"],
            "tape_review_json": row["t04_tape_review_json"],
            "owner_reapproval_requested": "false", "newly_certified": "false", "admitted": "false"}

def triage(raw, expected=LEDGER, flags=FLAGS):
    csv.field_size_limit(16*1024*1024)
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""), strict=True)
    seen, results = set(), []
    if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError("invalid header")
    for row in reader:
        if None in row or None in row.values():
            raise ValueError("ragged row")
        k = key(row)
        if k in seen:
            raise ValueError("duplicate key")
        seen.add(k)
        if row["t04_admitted"] != "false" or row["t04_conflict_review"] not in {"true","false"}:
            raise ValueError("invalid review controls")
        if row["t04_conflict_review"] == "true":
            results.append(classify(row))
    if len(seen) != expected or len(results) != flags:
        raise ValueError("population mismatch")
    return sorted(results, key=lambda r: key(r))

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    raw = (args.snapshot / "record_level_certification.csv").read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != PIN:
        raise ValueError("snapshot hash mismatch")
    records = triage(raw)
    summary = {"schema":"nepse-t04-conflict-triage/1", "input_sha256":digest,
               "ledger_records":LEDGER, "review_flags":FLAGS,
               "categories":dict(sorted(Counter(r["category"] for r in records).items())),
               "newly_certified_records":0, "admitted_records":0, "production":"HOLD",
               "technical_certification":"PENDING"}
    if args.output.exists():
        raise ValueError("output must be fresh")
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        stage = Path(tmp)/"triage"
        stage.mkdir()
        with (stage/"conflict_triage.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(records[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(records)
        summary["output_sha256"] = hashlib.sha256((stage/"conflict_triage.csv").read_bytes()).hexdigest()
        (stage/"summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True)+"\n")
        (stage/"SHA256SUMS.txt").write_text("".join(hashlib.sha256(f.read_bytes()).hexdigest()+"  "+f.name+"\n" for f in sorted(stage.iterdir())))
        stage.rename(args.output)
    print(json.dumps(summary, indent=2, sort_keys=True))

if __name__ == "__main__":
    main()
