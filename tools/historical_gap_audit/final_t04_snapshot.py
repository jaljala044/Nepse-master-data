"""T04 final review snapshot: preserve baseline evidence, never authorize admission."""
import argparse
import csv
import hashlib
import io
import json
import tempfile
from collections import Counter
from pathlib import Path
from decimal import Decimal

BASE = "9cdbb545297eeb0ae05d279babad72b164b0a84b"
CLOSURE_BLOB = "7f06ea2d466a0fcb60d27835f7517a0baf265a5b"
TURNOVER_BLOB = "2e880fc84225d030ec546f2f7dd1865df92559c5"
EXPECTED = 211311
KEYS = ("symbol", "security_id", "trade_date")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def rows(raw):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError("invalid CSV header")
    for row in reader:
        if None in row or None in row.values():
            raise ValueError("ragged row")
        yield row


def key(row):
    from datetime import date
    k = tuple(str(row[n]) for n in KEYS)
    if not all(k) or not k[1].isdigit() or date.fromisoformat(k[2]).isoformat() != k[2]:
        raise ValueError("invalid exact identity")
    return k


def index(records):
    result = {}
    for row in records:
        k = key(row)
        if k in result:
            raise ValueError("duplicate identity: " + str(k))
        result[k] = row
    return result


def verified(path, expected):
    raw = path.read_bytes()
    if digest(raw) != expected:
        raise ValueError("SHA256 mismatch: " + path.name)
    return raw


def discover(root, name, expected=None):
    matches = {}
    for path in sorted(root.rglob(name)):
        if path.is_file() and not path.is_symlink():
            raw = path.read_bytes()
            d = digest(raw)
            if expected is None or d == expected:
                matches.setdefault(d, path)
    if len(matches) != 1:
        raise ValueError("missing or ambiguous existing input: " + name)
    return next(iter(matches.values()))


def build(baseline, baseline_summary, candidates, observations, candidate_manifest,
          closure, turnover, expected=EXPECTED):
    base = index(rows(baseline))
    if len(base) != expected:
        raise ValueError("baseline population mismatch")
    bs = json.loads(baseline_summary)
    if bs["output_sha256"]["record_level_csv"] != digest(baseline):
        raise ValueError("baseline CSV not bound to summary")
    if bs["ledger_rows"] != expected or bs["admitted_records"] != 0:
        raise ValueError("baseline control mismatch")
    if git_blob(closure) != CLOSURE_BLOB or git_blob(turnover) != TURNOVER_BLOB:
        raise ValueError("owner evidence blob mismatch")
    cm = json.loads(candidate_manifest)
    if cm["schema"] != "nepse-turnover-candidate/v1":
        raise ValueError("wrong candidate schema")
    for name, raw in (("candidate_register.csv", candidates), ("observations.jsonl", observations)):
        if cm["outputs_sha256"][name] != digest(raw):
            raise ValueError("candidate evidence hash mismatch")
    if cm.get("admitted_records") != 0 or cm.get("certified") != 0:
        raise ValueError("unexpected candidate admission or certification")
    if cm.get("baseline_sha256") != bs.get("input_sha256"):
        # Candidate producer may additionally bind owner/manifest inputs in baseline summary.
        pins = cm.get("baseline_sha256", {})
        actual = bs.get("input_sha256", {})
        if not all(pins.get(n) == actual.get(n) and pins.get(n) for n in
                   ("ledger", "turnover", "overlay", "blockers", "ca_evidence")):
            raise ValueError("candidate/baseline input mismatch")
    ci = index(rows(candidates))
    if set(ci) - set(base):
        raise ValueError("orphan candidate identity")
    grouped = {}
    for line in observations.splitlines():
        o = json.loads(line)
        k = key(o)
        if k not in ci or o.get("certified") is not False or o.get("admitted") is not False:
            raise ValueError("invalid observation scope")
        grouped.setdefault(k, []).append(o)
    if set(grouped) != set(ci):
        raise ValueError("observation coverage mismatch")
    for k, r in ci.items():
        if r["certified"] != "False" or r["admitted"] != "False" or int(r["observations"]) != len(grouped[k]):
            raise ValueError("candidate register controls mismatch")
    owner = index(json.loads(closure)["records"])
    tape = index({**r, "trade_date": r["trading_date"]} for r in rows(turnover))
    if (set(owner) | set(tape)) - set(base):
        raise ValueError("owner evidence not in exact ledger")
    counts = Counter()
    result = []
    for k, r in sorted(base.items()):
        if r["admission_status_before"] != "BLOCKED" or r["admission_status_after"] != "BLOCKED" or r["eligibility_result"] != "BLOCKED":
            raise ValueError("baseline not wholly blocked")
        if any(name.startswith("t04_") for name in r):
            raise ValueError("baseline already contains T04 columns")
        o, t, c = owner.get(k), tape.get(k), ci.get(k)
        values = grouped.get(k, [])
        states = {(v["candidate_state"], Decimal(v["amount_npr"])) for v in values}
        if any(not n.is_finite() or n < 0 for _, n in states):
            raise ValueError("invalid candidate amount")
        if t:
            states.add(("OBSERVED_AMOUNT", Decimal(t["turnover_npr"])))
        if o:
            states.add(("OBSERVED_AMOUNT", Decimal(o["observed_turnover_npr"])))
        conflict = len(states) > 1 or bool(c and c["conflict"] == "True") or bool(o and o["technical_status"] == "NO_TRADE_CONFLICT_PRESERVED")
        original = r["turnover_overlap"] in ("CORROBORATED_OFFICIAL", "CORROBORATED_FLOORSHEET", "ROUNDING_VARIANCE", "FLOORSHEET_CONFLICT")
        category = "SOURCE_PRESENT" if original else "CANDIDATE_PRESENT" if states else "CANDIDATE_MISSING"
        counts[category] += 1
        counts["technical_conflict_review"] += int(conflict or r["turnover_recovery_cohort"] in ("MULTI_SOURCE_CONFLICT_REVIEW", "FLOORSHEET_CONFLICT_REVIEW", "ROUNDING_VARIANCE_REVIEW"))
        counts["owner_collection_closed_keys"] += int(bool(o or t))
        result.append({**r, "t04_coverage": category,
                       "t04_conflict_review": str(conflict or r["turnover_recovery_cohort"] in ("MULTI_SOURCE_CONFLICT_REVIEW", "FLOORSHEET_CONFLICT_REVIEW", "ROUNDING_VARIANCE_REVIEW")).lower(),
                       "t04_candidate_observations_json": json.dumps(values, sort_keys=True, separators=(",", ":")),
                       "t04_owner_closure_json": json.dumps(o, sort_keys=True, separators=(",", ":")) if o else "",
                       "t04_tape_review_json": json.dumps(t, sort_keys=True, separators=(",", ":")) if t else "",
                       "t04_technical_status": "PENDING_INDEPENDENT_CERTIFICATION",
                       "t04_admitted": "false"})
    return result, {"schema": "nepse-t04-review-snapshot/1", "owner_source_commit": BASE,
                    "ledger_records": expected, "counts": dict(sorted(counts.items())),
                    "technical_certification": "PENDING", "newly_certified_records": 0,
                    "blocked_records": expected, "admitted_records": 0, "production": "HOLD",
                    "ai_buy": "DISABLED", "input_sha256": {
                        name: digest(raw) for name, raw in (
                            ("baseline", baseline), ("baseline_summary", baseline_summary),
                            ("candidates", candidates), ("observations", observations),
                            ("candidate_manifest", candidate_manifest), ("closure", closure), ("turnover", turnover))}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--candidate-manifest", type=Path, help="Explicit existing physical candidate OUTPUT manifest")
    p.add_argument("--diagnostic-summary", type=Path, help="Explicit matching diagnostic summary")
    p.add_argument("--baseline-csv", type=Path, help="Explicit hash-bound diagnostic CSV")
    args = p.parse_args()
    root = args.root.resolve()
    repo = Path(__file__).resolve().parents[2]
    if args.output.exists():
        raise ValueError("output must be fresh")
    # Select the existing physical candidate manifest, not the hosted nine-row fixture.
    manifests = {}
    for path in ([args.candidate_manifest] if args.candidate_manifest else sorted(root.rglob("manifest.json"))):
        if not path.is_file() or path.is_symlink():
            continue
        raw = path.read_bytes()
        try:
            doc = json.loads(raw)
        except (ValueError, UnicodeError):
            continue
        if isinstance(doc, dict) and doc.get("schema") == "nepse-turnover-candidate/v1" and doc.get("candidate_present", 0) > 9:
            manifests.setdefault(digest(raw), (path, raw))
    if len(manifests) != 1:
        raise ValueError("expected exactly one physical candidate output manifest; found "
                         + str(len(manifests)) + ": " + ", ".join(str(v[0]) for v in manifests.values())
                         + "; use --candidate-manifest or expand --root")
    mp, mr = next(iter(manifests.values()))
    cm = json.loads(mr)
    cr = verified(mp.parent / "candidate_register.csv", cm["outputs_sha256"]["candidate_register.csv"])
    obs = verified(mp.parent / "observations.jsonl", cm["outputs_sha256"]["observations.jsonl"])
    summaries = {}
    for path in ([args.diagnostic_summary] if args.diagnostic_summary else sorted(root.rglob("summary.json"))):
        try:
            raw = path.read_bytes()
            doc = json.loads(raw)
            if doc.get("ledger_rows") == EXPECTED and doc.get("recovered_turnover", {}).get("output_manifest_sha256") == digest(mr):
                summaries.setdefault(digest(raw), (path, raw))
        except (ValueError, OSError, AttributeError):
            continue
    if len(summaries) != 1:
        raise ValueError("expected exactly one matching diagnostic summary; found "
                         + str(len(summaries)) + ": " + ", ".join(str(v[0]) for v in summaries.values())
                         + "; use --diagnostic-summary or expand --root")
    sp, sr = next(iter(summaries.values()))
    expected_csv = json.loads(sr)["output_sha256"]["record_level_csv"]
    if args.baseline_csv:
        bp = args.baseline_csv
    else:
        # The producer accepts a caller-selected CSV name (e.g. diagnostic.csv).
        matches = {}
        for path in sorted(sp.parent.glob("*.csv")):
            if path.is_file() and not path.is_symlink() and digest(path.read_bytes()) == expected_csv:
                matches.setdefault(expected_csv, path)
        if len(matches) != 1:
            raise ValueError("missing hash-matching diagnostic CSV; use --baseline-csv")
        bp = next(iter(matches.values()))
    base = verified(bp, json.loads(sr)["output_sha256"]["record_level_csv"])
    records, summary = build(base, sr, cr, obs, mr,
        (repo / "evidence/issue109_owner_collection_closure_2026-12-13.json").read_bytes(),
        (repo / "evidence/issue109_priority_recovery_turnover_2026-12-12.csv").read_bytes())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent, prefix=".t04-") as tmp:
        stage = Path(tmp) / "snapshot"
        stage.mkdir()
        with (stage / "record_level_certification.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(records[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(records)
        summary["output_sha256"] = {"record_level_certification.csv": digest((stage / "record_level_certification.csv").read_bytes())}
        (stage / "summary.json").write_text(json.dumps(summary, sort_keys=True, indent=2) + "\n")
        (stage / "SHA256SUMS.txt").write_text("".join(digest(f.read_bytes()) + "  " + f.name + "\n" for f in sorted(stage.iterdir())))
        stage.rename(args.output)
    print(json.dumps(summary, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
