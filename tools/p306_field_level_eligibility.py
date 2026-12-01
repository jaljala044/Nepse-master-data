"""P306: field-level historical data eligibility for P301 OHLCV conflict records.

Joins the P301 record-level adjudication ledger (1,352 devin-owned
OHLCV_RECONCILIATION_CONFLICT gaps) with the P296 chronology-aware OHLCV v3
per-field availability and the P301 duplicate-contract impact ledger.

Eligibility semantics (research-only, admitted_records=0):
- open/close require VERIFIED_CHRONOLOGY; all 1,352 gap symbol-dates are
  FILE_ORDER_ONLY (kaggle contract IDs are not verified execution order,
  P286) => HOLD_CHRONOLOGY_UNRESOLVED. close_semantics_difference rows
  additionally HOLD_CLOSE_SEMANTICS pending official close definition.
- high/low/volume/turnover/txn_count are order-independent aggregates and
  are ELIGIBLE_RESEARCH_SINGLE_SOURCE when not conflicted. Internally
  consistent != independently verified: single-lineage kaggle floorsheet
  tape only.
- Conflicted fields keep their P301 verdict: INTERNALLY_RECONCILED and
  SECONDARY_CONSENSUS_* become research-eligible tiers; unresolved
  conflicts stay HOLD_CONFLICT_UNRESOLVED.
- turnover depends on the full rate*qty tape; HOLD_DEPENDENT when volume
  is unresolved. txn_count/volume/turnover on symbol-dates containing
  duplicate contracts are CONDITIONAL on the pending dedup policy.
- Broker fields are NOT eligible: P303 produced a snapshot-only SEBON
  broker list with no effective-dated code mapping.

Outputs:
- evidence/p306_field_level_eligibility_2026-12-01.csv  (gap x field rows)
- evidence/p306_field_level_eligibility_2026-12-01.json (summary + export)
- evidence/p306_consensus_review_package_2026-12-01.{csv,json} (14 candidates)
"""
import csv, json, re
from pathlib import Path
from collections import Counter, defaultdict

ROOT = Path(".")
EV = ROOT / "evidence"
V3 = EV / "p296_chronology_ohlcv"
ADJ_CSV = EV / "p301_ohlcv_conflict_adjudication_2026-12-01.csv"
DUP_CSV = EV / "p301_duplicate_contract_impact_2026-12-01.csv"
STAMP = "2026-12-01"

OHLCV_FIELDS = ["open", "high", "low", "close", "volume", "turnover", "txn_count"]
ORDER_INDEPENDENT = {"high", "low", "volume", "turnover", "txn_count"}

ELIGIBLE_SINGLE = "ELIGIBLE_RESEARCH_SINGLE_SOURCE"
ELIGIBLE_RECONCILED = "ELIGIBLE_RESEARCH_RECONCILED"
ELIGIBLE_CONSENSUS = "ELIGIBLE_RESEARCH_SECONDARY_CONSENSUS"
ELIGIBLE_COND_DUP = "ELIGIBLE_RESEARCH_CONDITIONAL_DUPLICATE_POLICY"
HOLD_CHRONOLOGY = "HOLD_CHRONOLOGY_UNRESOLVED"
HOLD_SEMANTICS = "HOLD_CLOSE_SEMANTICS_EXTERNAL_EVIDENCE"
HOLD_CONFLICT = "HOLD_CONFLICT_UNRESOLVED"
HOLD_DEPENDENT = "HOLD_DEPENDENT_ON_VOLUME"

AUTH = "RESEARCH_ONLY_REQUIRES_RELEASE_GATE_AND_INDEPENDENT_APPROVAL"


def load_adjudication():
    with open(ADJ_CSV, newline="") as f:
        return list(csv.DictReader(f))


def load_duplicates():
    """symbol-date pairs containing >=1 reproduced duplicate contract."""
    pairs = set()
    if not DUP_CSV.exists():
        return pairs
    with open(DUP_CSV, newline="") as f:
        for r in csv.DictReader(f):
            pairs.add((r["trade_date"], r["symbol"]))
    return pairs


def load_v3_chronology(dates):
    """(date,symbol) -> chronology/oc_status from P296 v3."""
    chrono = {}
    for d in dates:
        p = V3 / f"{d}.csv"
        if not p.exists():
            continue
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                chrono[(r["date"], r["symbol"])] = (
                    r["chronology"], r["oc_status"], r["source"])
    return chrono


def field_verdicts(row):
    try:
        return {fv["field"]: fv for fv in json.loads(row["field_verdicts"])}
    except Exception:
        return {}


def conflicted_fields(row):
    return set(filter(None, row["fields"].split("|")))


def parse_consensus_value(detail):
    """'recon=X|control=Y|srijan=Y' -> (recon, agreed)."""
    m = re.match(r"recon=(.*?)\|control=(.*?)\|srijan=(.*)", detail or "")
    if not m:
        return "", ""
    return m.group(1), m.group(2)


def eligibility_for(field, row, fv, chrono_status, has_dup):
    """Return (status, evidence_quality, proposed_value, restriction)."""
    disp = row["p269_disposition"]
    cls = row["conflict_class"]
    conflicted = field in conflicted_fields(row)

    if field in ("open", "close"):
        if cls == "close_semantics_difference" and field == "close":
            return HOLD_SEMANTICS, "official_close_definition_unavailable", "", \
                "last_trade_vs_official_close_vs_vendor_convention unresolved"
        if conflicted or fv.get(field, {}).get("verdict") == "CHRONOLOGY_UNRESOLVED":
            return HOLD_CHRONOLOGY, "chronology_FILE_ORDER_ONLY", "", \
                "contract IDs/file order not verified execution chronology (P286)"
        # open/close on non-conflicted fields of a gap row: still chronology-held
        return HOLD_CHRONOLOGY, "chronology_FILE_ORDER_ONLY", "", \
            "open/close emitted only for VERIFIED_CHRONOLOGY sources (P296)"

    # order-independent fields
    verdict = fv.get(field, {}).get("verdict")
    if conflicted:
        if verdict == "INTERNALLY_RECONCILED":
            return ELIGIBLE_RECONCILED, "recon_v2_internal_consistency", "", \
                "internally consistent; not independently verified"
        if verdict and verdict.startswith("SECONDARY_CONSENSUS"):
            _, agreed = parse_consensus_value(fv[field].get("detail", ""))
            return ELIGIBLE_CONSENSUS, verdict.lower(), agreed, \
                "secondary consensus is not official exchange verification"
        return HOLD_CONFLICT, "unresolved_source_conflict", "", \
            "conflicted field without adjudication evidence"

    # not a conflicted field on this gap row
    quality = "single_lineage_kaggle_floorsheet_tape"
    restriction = "order-independent aggregate; single source lineage"
    vol_verdict = (fv.get("volume", {}).get("verdict") or "")
    vol_unresolved = ("volume" in conflicted_fields(row)
                      and not vol_verdict.startswith(
                          ("INTERNALLY_RECONCILED", "SECONDARY_CONSENSUS")))
    if field == "turnover" and vol_unresolved:
        return HOLD_DEPENDENT, "depends_on_unresolved_volume", "", \
            "turnover inherits unresolved volume conflict"
    if has_dup and field in ("volume", "turnover", "txn_count"):
        return (ELIGIBLE_COND_DUP,
                quality + ";duplicate_contract_pending", "",
                "once-vs-twice counting pending authorized dedup policy")
    return ELIGIBLE_SINGLE, quality, "", restriction


def build():
    adj = load_adjudication()
    dup_pairs = load_duplicates()
    dates = sorted({r["trade_date"] for r in adj})
    chrono = load_v3_chronology(dates)

    ledger = []
    consensus_pkg = []
    status_counts = Counter()
    for row in adj:
        key = (row["trade_date"], row["symbol"])
        ch, oc, src = chrono.get(key, ("MISSING", "MISSING", ""))
        fv = field_verdicts(row)
        has_dup = key in dup_pairs
        ca_basis = row["ca_basis"]
        lineage = "kaggle_floorsheet"
        for field in OHLCV_FIELDS:
            status, quality, proposed, restriction = eligibility_for(
                field, row, fv, ch, has_dup)
            if (has_dup and field in ("volume", "turnover", "txn_count")
                    and status.startswith("ELIGIBLE")
                    and status != ELIGIBLE_COND_DUP):
                status = ELIGIBLE_COND_DUP
                restriction = (restriction + "; " if restriction else "") + \
                    "once-vs-twice counting pending authorized dedup policy"
            status_counts[status] += 1
            fvv = fv.get(field, {})
            ledger.append({
                "gap_id": row["gap_id"], "trade_date": row["trade_date"],
                "symbol": row["symbol"], "field": field,
                "eligibility": status,
                "conflict_class": row["conflict_class"],
                "p301_disposition": row["p269_disposition"],
                "field_verdict": fvv.get("verdict", ""),
                "proposed_value": proposed,
                "evidence_quality": quality,
                "chronology_status": ch,
                "oc_status": oc,
                "source_lineage": lineage,
                "adjustment_basis": ca_basis,
                "independently_verified": "false",
                "restrictions": restriction,
                "authorization": AUTH,
                "admitted_records": 0,
            })
        # consensus review package rows (T04)
        for field, fvv in fv.items():
            if (fvv.get("verdict") or "").startswith("SECONDARY_CONSENSUS"):
                recon_v, agreed = parse_consensus_value(fvv.get("detail", ""))
                consensus_pkg.append({
                    "gap_id": row["gap_id"], "trade_date": row["trade_date"],
                    "symbol": row["symbol"], "field": field,
                    "original_recon_value": recon_v,
                    "proposed_consensus_value": agreed,
                    "verdict": fvv["verdict"],
                    "detail": fvv.get("detail", ""),
                    "gap_level_disposition": row["p269_disposition"],
                    "source_lineage": "recon_v2(kaggle) vs chukul_control vs srijan_sharesansar_lineage",
                    "field_semantics": field,
                    "adjustment_basis": ca_basis,
                    "chronology_status": ch,
                    "rejection_conditions": "reject if official control contradicts; reject if CA basis established; reject if identity mismatch confirmed; not canonical admission",
                    "admitted_records": 0,
                })
    return ledger, consensus_pkg, status_counts, len(adj)


def write_csv(path, rows, fields):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main():
    ledger, pkg, counts, n_gaps = build()
    lfields = list(ledger[0].keys())
    pfields = list(pkg[0].keys()) if pkg else ["gap_id"]
    write_csv(EV / f"p306_field_level_eligibility_{STAMP}.csv", ledger, lfields)
    write_csv(EV / f"p306_consensus_review_package_{STAMP}.csv", pkg, pfields)

    # per-gap rollup for machine-readable export
    per_gap = defaultdict(lambda: {"eligible": [], "held": []})
    for r in ledger:
        (per_gap[(r["gap_id"], r["trade_date"], r["symbol"])]["eligible"]
         if r["eligibility"].startswith("ELIGIBLE")
         else per_gap[(r["gap_id"], r["trade_date"], r["symbol"])]["held"]
         ).append(r["field"] + ":" + r["eligibility"])
    export = {
        "artifact": "p306_field_level_eligibility",
        "generated": STAMP,
        "gap_records": n_gaps,
        "field_rows": len(ledger),
        "eligibility_status_counts": dict(counts),
        "consensus_field_verdicts": len(pkg),
        "consensus_gap_records": len({p["gap_id"] for p in pkg}),
        "consensus_gap_level_dispositions": dict(Counter(
            p["gap_level_disposition"] for p in pkg)),
        "per_gap": [
            {"gap_id": k[0], "trade_date": k[1], "symbol": k[2],
             "eligible_fields": v["eligible"], "held_fields": v["held"]}
            for k, v in sorted(per_gap.items())
        ],
        "broker_field_eligibility": "NOT_ELIGIBLE_NO_EFFECTIVE_DATED_BROKER_CODE_MAPPING (P303 snapshot only)",
        "authorization": AUTH,
        "admitted_records": 0,
        "production_activation": False,
        "backtest_eligibility": False,
        "training_eligibility": False,
    }
    (EV / f"p306_field_level_eligibility_{STAMP}.json").write_text(
        json.dumps(export, indent=1))
    (EV / f"p306_consensus_review_package_{STAMP}.json").write_text(
        json.dumps({"artifact": "p306_consensus_review_package", "generated": STAMP,
                    "candidates": pkg, "admitted_records": 0}, indent=1))
    print(json.dumps({"gap_records": n_gaps, "field_rows": len(ledger),
                      "status_counts": dict(counts),
                      "consensus_field_verdicts": len(pkg),
                      "consensus_gap_records": export["consensus_gap_records"],
                      "gap_level_dispositions":
                          export["consensus_gap_level_dispositions"]}))


if __name__ == "__main__":
    main()
