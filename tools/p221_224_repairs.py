"""P221-P224: repair P207 state machine, P220 runner, CA schema,
CA attribution."""
import csv
import gzip
import json
import re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAGE = ROOT / "data" / "staging"


def fdate(p):
    m = re.search(r"(20\d\d)[-_](\d\d)[-_](\d\d)", p.name)
    if not m:
        return ""
    try:
        return date(*map(int, m.groups())).isoformat()
    except ValueError:
        return ""


def in_scope(d):
    return bool(d) and "2015" <= d[:4] <= "2026" and len(d) >= 10


# ---------- P221 corrected state machine ----------
def p221():
    cal = {}
    for r in csv.DictReader(open(ROOT / "calendar/trading_calendar.csv",
                                 newline="", encoding="utf-8-sig")):
        cal[r["date"]] = r["status"]
    per_date = defaultdict(lambda: {"sources": set(), "rows": 0,
                                    "contracts": set(), "malformed": 0,
                                    "empty": 0})
    specs = [
        ("kaggle", STAGE / "kaggle_floorsheet", "**/*_floorsheet.csv", "csv"),
        ("hf", STAGE / "hf_floorsheet", "*.csv.gz", "csv"),
        ("mazinod13", STAGE / "mazinod13_floorsheet", "*.csv", "csv"),
        ("samir_repo", STAGE / "samir_repo_floorsheet", "*.csv", "csv"),
        ("samir", STAGE / "samir_floorsheet_2026-04", "*.csv", "csv"),
        ("rajeevpaudel", STAGE / "rajeevpaudel_floorsheet_raw", "**/*.csv",
         "csv"),
        ("chukul_bydate", STAGE / "chukul_floorsheet/bydate", "*.json", "json"),
        ("yonepse", STAGE / "yonepse_floorsheet_tail", "*.json", "json"),
        ("yonepse_gaps", STAGE / "yonepse_floorsheet_gaps", "*.json", "json"),
    ]
    for src, base, pat, kind in specs:
        if not base.exists():
            continue
        for p in base.glob(pat):
            if not p.is_file():
                continue
            d = fdate(p)
            if not in_scope(d):
                continue
            e = per_date[d]
            e["sources"].add(src)
            try:
                if kind == "json":
                    rows = json.loads(p.read_text())
                    if isinstance(rows, dict):
                        tx = rows.get("transactions")
                        e["rows"] += len(tx) if isinstance(tx, list) else 0
                        e["empty"] += 0 if tx else 1
                    elif isinstance(rows, list):
                        e["rows"] += len(rows)
                        e["empty"] += 0 if rows else 1
                    else:
                        e["malformed"] += 1
                else:
                    f = gzip.open(p, "rt", encoding="utf-8-sig",
                                  newline="") if p.suffix == ".gz" \
                        else open(p, encoding="utf-8-sig", newline="")
                    n = sum(1 for _ in csv.DictReader(f))
                    f.close()
                    e["rows"] += n
                    e["empty"] += 0 if n else 1
            except Exception:
                e["malformed"] += 1
    rows_out = []
    all_dates = sorted(set(per_date) | {d for d in cal if in_scope(d)})
    for d in all_dates:
        e = per_date.get(d, {"sources": set(), "rows": 0, "malformed": 0,
                             "empty": 0})
        st = cal.get(d)
        is_open = st in ("verified_open", "project_accepted_open",
                         "verified_exceptional_open")
        if st is None:
            state = ("CONFLICTING_SOURCE_STATUS" if e["sources"]
                     else "CALENDAR_STATUS_UNKNOWN")
        elif not is_open:
            state = ("CLOSED_DATE_FILE_PRESENT" if e["sources"]
                     else "CLOSED_SESSION_NO_TRANSACTIONS")
        elif e["malformed"]:
            state = "OPEN_SESSION_FILE_MALFORMED"
        elif not e["sources"]:
            state = "OPEN_SESSION_FILE_MISSING"
        elif e["empty"] and e["rows"] == 0:
            state = "OPEN_SESSION_FILE_EMPTY"
        elif e["rows"] == 0:
            state = "OPEN_SESSION_FILE_PARTIAL"
        else:
            state = "VERIFIED_OPEN_WITH_TRANSACTIONS"
        rows_out.append({"date": d, "calendar_status": st or "",
                         "sources": "|".join(sorted(e["sources"])),
                         "n_sources": len(e["sources"]), "rows": e["rows"],
                         "state": state})
    with open(EV / "p221_floorsheet_daily_coverage.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows_out[0]))
        w.writeheader()
        w.writerows(rows_out)
    states = Counter(r["state"] for r in rows_out)
    open_denom = sum(1 for r in rows_out
                     if r["calendar_status"] in
                     ("verified_open", "project_accepted_open",
                      "verified_exceptional_open"))
    summary = {
        "task": "P221", "generated": "2026-12-01",
        "states": dict(states),
        "open_session_denominator": open_denom,
        "closed_session_denominator": sum(
            1 for r in rows_out if r["calendar_status"] and
            r["calendar_status"] not in
            ("verified_open", "project_accepted_open",
             "verified_exceptional_open")),
        "unknown_calendar_dates": states.get("CALENDAR_STATUS_UNKNOWN", 0),
        "conflicting_dates": states.get("CONFLICTING_SOURCE_STATUS", 0),
        "coverage_pct": round(100 * states.get(
            "VERIFIED_OPEN_WITH_TRANSACTIONS", 0) / max(1, open_denom), 2),
        "note": "partial/malformed never counted as verified; "
                "denominators separated",
        "admitted_records": 0,
    }
    (EV / "p221_floorsheet_coverage_summary.json").write_text(
        json.dumps(summary, indent=1) + "\n")
    return summary


# ---------- P222 fixed acceptance runner ----------
def p222():
    REQUIRED = {
        "P206": ["p206_complete_source_inventory.json"],
        "P207": ["p207_floorsheet_coverage_summary.json",
                 "p207_floorsheet_daily_coverage.csv"],
        "P208": ["p208_security_lifecycle_reconciliation.json",
                 "p208_security_historical_coverage.csv"],
        "P209": ["p209_normalizer_schema_registered.json",
                 "../schemas/floorsheet/floorsheet_normalized_v1.json"],
        "P210": ["p210_contract_id_audit_summary.json"],
        "P211": ["p211_financial_integrity_summary.json"],
        "P212": ["p212_independent_coverage_report.json"],
        "P213": ["p213_reconstruction_spec.json"],
        "P214": ["p214_ohlcv_quality_summary.json"],
        "P215": ["p215_verified_trading_calendar_summary.json"],
        "P216": ["p216_ca_schema_inspection.json"],
        "P217": ["p217_lifecycle_summary.json",
                 "p217_security_identity_master.csv"],
        "P218": ["p218_broker_summary.json"],
        "P219": ["p219_historical_coverage_certification.json",
                 "p219_historical_quality_scores.csv"],
        "P221": ["p221_floorsheet_coverage_summary.json",
                 "p221_floorsheet_daily_coverage.csv"],
        "P223": ["p223_ca_normalized_events.csv",
                 "p223_ca_normalization_summary.json"],
        "P224": ["p224_ca_attribution_register.csv",
                 "p224_ca_attribution_summary.json"],
    }
    stage_status = {}
    all_ok = True
    for stage, files in REQUIRED.items():
        missing = []
        bad_json = []
        for rel in files:
            p = EV / rel
            if not p.exists():
                missing.append(rel)
            elif rel.endswith(".json"):
                try:
                    d = json.loads(p.read_text())
                    if d.get("admitted_records") not in (0, None):
                        bad_json.append(rel + ":admitted!=0")
                except Exception:
                    bad_json.append(rel + ":invalid")
        stage_status[stage] = {
            "status": ("FAILED" if missing or bad_json else "COMPLETE"),
            "missing": missing, "errors": bad_json}
        if missing or bad_json:
            all_ok = False
    out = {
        "task": "P222", "generated": "2026-12-01",
        "stage_status": stage_status,
        "all_required_present": all_ok,
        "note": "checks defined outputs before existence; arbitrary "
                "p2*_*.json not counted",
        "admitted_records": 0,
    }
    (EV / "p222_acceptance_runner_fixed.json").write_text(
        json.dumps(out, indent=1) + "\n")
    return out


# ---------- P223 CA normalization ----------
def p223():
    events = []
    # corporate_actions.csv
    p1 = ROOT / "verified/corporate_actions/corporate_actions.csv"
    if p1.exists():
        for r in csv.DictReader(open(p1, newline="", encoding="utf-8-sig")):
            events.append({
                "symbol": r.get("symbol", ""),
                "event_type": r.get("event_type", ""),
                "announced_date": r.get("announced_date", ""),
                "event_date": r.get("event_date", ""),
                "quantity_ratio": r.get("quantity_ratio", ""),
                "subscription_price_npr": r.get("subscription_price_npr", ""),
                "reference_price_npr": r.get("reference_price_npr", ""),
                "adjusted_base_npr": r.get("adjusted_base_npr", ""),
                "price_factor": r.get("price_factor", ""),
                "source": "corporate_actions.csv",
                "verification_status": r.get("verification_status", ""),
                "raw": dict(r),
            })
    # corporate_actions_zeuton.csv
    p2 = ROOT / "verified/corporate_actions/corporate_actions_zeuton.csv"
    if p2.exists():
        for r in csv.DictReader(open(p2, newline="", encoding="utf-8-sig")):
            events.append({
                "symbol": r.get("symbol", ""),
                "event_type": r.get("action_type", ""),
                "announced_date": "",
                "event_date": "",  # bs_year_label is BS, not AD — keep raw
                "bs_year_label": r.get("bs_year_label", ""),
                "detail_raw": r.get("detail_raw", ""),
                "value": r.get("value", ""),
                "source": "corporate_actions_zeuton.csv",
                "verification_status": r.get("verification_status", ""),
                "raw": dict(r),
            })
    # dedupe identical
    seen = set()
    deduped = []
    for e in events:
        k = json.dumps(e["raw"], sort_keys=True)
        if k not in seen:
            seen.add(k)
            deduped.append(e)
    out_fields = ["symbol", "event_type", "announced_date", "event_date",
                  "bs_year_label", "quantity_ratio", "price_factor",
                  "source", "verification_status"]
    with open(EV / "p223_ca_normalized_events.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=out_fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(deduped)
    summary = {
        "task": "P223", "generated": "2026-12-01",
        "raw_events": len(events), "deduped": len(deduped),
        "by_source": dict(Counter(e["source"] for e in deduped)),
        "by_type": dict(Counter(e["event_type"] for e in deduped)),
        "symbols": len({e["symbol"] for e in deduped}),
        "note": "event_date left empty for zeuton BS-year rows — no AD "
                "ex-date inferred without evidence",
        "admitted_records": 0,
    }
    (EV / "p223_ca_normalization_summary.json").write_text(
        json.dumps(summary, indent=1) + "\n")
    return summary


# ---------- P224 CA attribution ----------
def p224():
    reg = list(csv.DictReader(open(
        EV / "p184_ohlcv_divergence_register_2026-12-01.csv",
        newline="", encoding="utf-8-sig")))
    price_rows = [r for r in reg if r["class"] in
                  ("ohl_price_discrepancy", "price_and_volume_discrepancy")]
    # load normalized CA events
    ca_by_sym = defaultdict(list)
    p223 = EV / "p223_ca_normalized_events.csv"
    if p223.exists():
        for e in csv.DictReader(open(p223, newline="", encoding="utf-8-sig")):
            for dk in ("event_date", "announced_date"):
                d = e.get(dk, "")
                if d and re.match(r"20\d\d-\d\d-\d\d", d):
                    ca_by_sym[e["symbol"]].append(
                        {"date": d[:10], "type": e["event_type"],
                         "source": e["source"]})
                    break
    out_rows = []
    counts = Counter()
    for r in price_rows:
        sym, d = r["symbol"], r["date"]
        evs = ca_by_sym.get(sym, [])
        near = [e for e in evs
                if abs((date.fromisoformat(d) -
                        date.fromisoformat(e["date"])).days) <= 15]
        if not evs:
            verdict = "NO_MATCHING_EVENT_IN_AVAILABLE_DATA"
        elif near:
            # check price ratio plausibility for bonus/rights/split
            try:
                z, c = eval(r["zeuton"]), eval(r["chukul"])
                ratio = float(c[3]) / float(z[3]) if float(z[3]) else None
            except Exception:
                ratio = None
            types = {e["type"].lower() for e in near}
            if ratio and any(t in " ".join(types) for t in
                             ("bonus", "rights", "split", "merger")):
                verdict = "PLAUSIBLE_CORPORATE_ACTION"
            else:
                verdict = "AMBIGUOUS_EVENT"
        else:
            verdict = "UNAVAILABLE_SOURCE_EVIDENCE"
        counts[verdict] += 1
        out_rows.append({"symbol": sym, "date": d, "class": r["class"],
                         "verdict": verdict,
                         "near_events": json.dumps(near[:3])})
    with open(EV / "p224_ca_attribution_register.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0]) if out_rows
                           else ["symbol"])
        if out_rows:
            w.writeheader()
            w.writerows(out_rows)
    summary = {"task": "P224", "generated": "2026-12-01",
               "rows": len(out_rows), "verdicts": dict(counts),
               "note": "CONFIRMED requires ex-date + ratio evidence; "
                       "none asserted without it",
               "admitted_records": 0}
    (EV / "p224_ca_attribution_summary.json").write_text(
        json.dumps(summary, indent=1) + "\n")
    return summary


def main():
    for name, fn in [("P221", p221), ("P222", p222), ("P223", p223),
                     ("P224", p224)]:
        try:
            r = fn()
            print(name, "done", str(r)[:200])
        except Exception as e:
            print(name, "ERROR", e)


if __name__ == "__main__":
    main()
