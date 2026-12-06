#!/usr/bin/env python3
"""Generate Agent-8 final unified research-generation inputs.

Builds the deduplicated Agent-6 research history bundle and the
Agent-10 event-level CA clearance ledger consumed by
``tools/canonical_release.py``. All outputs are RESEARCH_ONLY and carry
``admitted_records=0``.
"""
import csv
import gzip
import hashlib
import json
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "evidence"

NU_CSV = EVID / "agent6_nonuniverse_price_histories_2026-12-03.csv"
NU_PROV = EVID / "agent6_nonuniverse_history_provenance_2026-12-03.json"
HD_CSV = EVID / "agent6_chukul_historydata_recovered_ohlcv_2026-12-03.csv"
HD_MANIFEST = EVID / "agent6_chukul_historydata_recovery_manifest_2026-12-03.json"
G12_CSV = EVID / "g12_effective_dated_security_master_2026-12-04.csv"
CAL_CSV = ROOT / "calendar" / "trading_calendar.csv"
OUT_CSV = EVID / "agent8_deduplicated_research_history_2026-12-04.csv"
OUT_JSON = EVID / "agent8_deduplicated_research_history_2026-12-04.json"

CA_JSON = EVID / "agent10_ca_clearance_2026-12-03.json"
CA_EVENTS_CSV = EVID / "agent10_ca_clearance_events_2026-12-03.csv"
CA_EVENTS_JSON = EVID / "agent10_ca_clearance_events_2026-12-03.json"
INPUTS_JSON = EVID / "final_unified_generation_inputs_2026-12-04.json"

DEDUP_FIELDS = [
    "security_id", "symbol", "trade_date", "open", "high", "low",
    "close", "volume", "price_basis", "candidate_set", "source_id",
    "source_record", "provenance_ref", "population", "instrument_class",
    "lifecycle_status", "session_status", "verification_status",
    "geometry_status", "geometry_reason",
]
CA_EVENT_FIELDS = [
    "date", "symbol", "security_id", "application_id", "event_kind",
    "fiscal_year", "fy_plausible", "added_date", "amounts",
    "unit_verification", "generic_corroboration", "n_dates_extracted",
    "book_close_mentioned", "effective_mentioned", "approval_language",
    "identity_mismatches", "documents", "approval_status",
    "event_decision", "record_decision", "admitted_records",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def dec(value):
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None


def geometry_status(row):
    o, h, l, c = (dec(row.get(k)) for k in ("open", "high", "low", "close"))
    v = dec(row.get("volume"))
    if None in (o, h, l, c, v):
        return "GEOMETRY_FAIL", "non_decimal_ohlcv"
    if min(o, h, l, c) <= 0:
        return "GEOMETRY_FAIL", "nonpositive_price"
    if v < 0:
        return "GEOMETRY_FAIL", "negative_volume"
    if not (l <= min(o, c) and h >= max(o, c)):
        return "GEOMETRY_FAIL", "invalid_candle_geometry"
    return "GEOMETRY_PASS", ""


def load_master():
    master = {}
    with open(G12_CSV, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            master[row["symbol"]] = row
    return master


def load_calendar():
    cal = {}
    with open(CAL_CSV, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            cal[row["date"]] = row.get("status", "")
    return cal


def base_row(row, master, cal, population, provenance_ref):
    sym = row["symbol"]
    m = master.get(sym, {})
    gstatus, greason = geometry_status(row)
    return {
        "security_id": m.get("security_id", ""),
        "symbol": sym,
        "trade_date": row["trade_date"],
        "open": row.get("open", ""),
        "high": row.get("high", ""),
        "low": row.get("low", ""),
        "close": row.get("close", ""),
        "volume": row.get("volume", ""),
        "price_basis": "raw",
        "candidate_set": "agent6_deduplicated_research_bundle",
        "source_id": "chukul_historydata",
        "source_record": f"chukul_historydata:{sym}",
        "provenance_ref": provenance_ref,
        "population": population,
        "instrument_class": m.get("instrument_class", ""),
        "lifecycle_status": m.get("lifecycle_class", ""),
        "session_status": cal.get(row["trade_date"],
                                  "absent_from_calendar"),
        "verification_status": "RESEARCH_ONLY_UNADMITTED",
        "geometry_status": gstatus,
        "geometry_reason": greason,
    }


def build_deduplicated_history():
    master = load_master()
    cal = load_calendar()
    prov = json.loads(NU_PROV.read_text())
    prov_detail = prov.get("symbols_detail") or {}
    nu_symbols = set(prov_detail)
    hd_manifest = json.loads(HD_MANIFEST.read_text())
    hd_sha = hd_manifest.get("file_sha256") or {}

    nu_keys = {}
    stats = Counter()
    symbols = set()
    dates = set()
    population_counts = Counter()
    session_counts = Counter()
    geometry_counts = Counter()
    overlap_keys = 0
    overlap_diffs = 0

    with open(NU_CSV, newline="", encoding="utf-8-sig",
              errors="replace") as fin, \
            open(OUT_CSV, "w", newline="") as fout:
        rdr = csv.DictReader(fin)
        w = csv.DictWriter(fout, fieldnames=DEDUP_FIELDS)
        w.writeheader()
        for row in rdr:
            sym = row["symbol"]
            detail = prov_detail.get(sym)
            if detail is None:
                raise ValueError(f"missing nonuniverse provenance: {sym}")
            key = (sym, row["trade_date"])
            nu_keys[key] = (row.get("open"), row.get("high"),
                            row.get("low"), row.get("close"),
                            row.get("volume"))
            prov_ref = (f"{detail['sha256']}:"
                        f"{detail['source_file']}")
            out = base_row(row, master, cal,
                           "nonuniverse_price_histories", prov_ref)
            w.writerow(out)
            stats["rows"] += 1
            symbols.add(sym)
            dates.add(row["trade_date"])
            population_counts[out["population"]] += 1
            session_counts[out["session_status"]] += 1
            geometry_counts[out["geometry_status"]] += 1

        with open(HD_CSV, newline="", encoding="utf-8-sig",
                  errors="replace") as hin:
            hrd = csv.DictReader(hin)
            for row in hrd:
                sym = row["symbol"]
                key = (sym, row["trade_date"])
                if sym in nu_symbols:
                    if key in nu_keys:
                        overlap_keys += 1
                        if nu_keys[key] != (row.get("open"),
                                            row.get("high"),
                                            row.get("low"),
                                            row.get("close"),
                                            row.get("volume")):
                            overlap_diffs += 1
                    continue
                sha = hd_sha.get(sym)
                if not sha:
                    raise ValueError(f"missing historydata sha256: {sym}")
                prov_ref = (f"{sha}:"
                            f"data/staging/chukul_historydata/{sym}.json")
                out = base_row(row, master, cal,
                               "historydata_recovered_nonuniverse_symbols",
                               prov_ref)
                w.writerow(out)
                stats["rows"] += 1
                symbols.add(sym)
                dates.add(row["trade_date"])
                population_counts[out["population"]] += 1
                session_counts[out["session_status"]] += 1
                geometry_counts[out["geometry_status"]] += 1

    doc = {
        "artifact": "agent8_deduplicated_research_history",
        "generated": "2026-12-04",
        "admitted_records": 0,
        "status": "READY_FOR_INDEPENDENT_REVIEW",
        "deduplication": {
            "rule": ("prefer nonuniverse_price_histories rows on shared "
                     "(symbol,trade_date); historydata file contributes "
                     "only symbols NOT in the 77-symbol nonuniverse set"),
            "overlap_keys_nu_vs_historydata": overlap_keys,
            "overlap_value_diffs": overlap_diffs,
            "rows": stats["rows"],
            "symbols": len(symbols),
            "dates": len(dates),
            "first_date": min(dates),
            "last_date": max(dates),
        },
        "population_counts": dict(population_counts),
        "session_status_counts": dict(session_counts),
        "geometry_counts": dict(geometry_counts),
        "inputs": {
            "nonuniverse_price_histories": {
                "path": str(NU_CSV.relative_to(ROOT)),
                "sha256": sha256_file(NU_CSV),
            },
            "nonuniverse_history_provenance": {
                "path": str(NU_PROV.relative_to(ROOT)),
                "sha256": sha256_file(NU_PROV),
            },
            "historydata_recovered_ohlcv": {
                "path": str(HD_CSV.relative_to(ROOT)),
                "sha256": sha256_file(HD_CSV),
            },
            "historydata_recovery_manifest": {
                "path": str(HD_MANIFEST.relative_to(ROOT)),
                "sha256": sha256_file(HD_MANIFEST),
            },
            "g12_security_master": {
                "path": str(G12_CSV.relative_to(ROOT)),
                "sha256": sha256_file(G12_CSV),
            },
            "trading_calendar": {
                "path": str(CAL_CSV.relative_to(ROOT)),
                "sha256": sha256_file(CAL_CSV),
            },
        },
        "output": {
            "path": str(OUT_CSV.relative_to(ROOT)),
            "sha256": sha256_file(OUT_CSV),
            "rows": stats["rows"],
        },
        "restrictions": [
            "research_only; admitted_records=0",
            "source-invalid candles retained with geometry_status=GEOMETRY_FAIL",
            "non-session bars flagged via session_status; never certified",
            "lifecycle/certification gates unchanged",
        ],
    }
    # row counts for named equities
    counts = Counter()
    with open(OUT_CSV, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row["symbol"] in {"NABIL", "ADBL", "BHPL", "GHL", "HPPL"}:
                counts[row["symbol"]] += 1
    doc["symbol_row_counts"] = dict(counts)
    doc["nabil_rows"] = counts.get("NABIL", 0)
    doc["adbl_rows"] = counts.get("ADBL", 0)
    OUT_JSON.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return doc


def build_ca_events():
    doc = json.loads(CA_JSON.read_text())
    records = doc.get("records") or []
    event_count = 0
    kind_counts = Counter()
    event_decision_counts = Counter()
    record_decision_counts = Counter()
    with open(CA_EVENTS_CSV, "w", newline="") as fout:
        w = csv.DictWriter(fout, fieldnames=CA_EVENT_FIELDS)
        w.writeheader()
        for rec in records:
            record_decision_counts[rec.get("record_decision", "")] += 1
            try:
                events = json.loads(rec.get("events") or "[]")
            except json.JSONDecodeError:
                events = []
            for ev in events:
                event_count += 1
                kind_counts[ev.get("kind", "")] += 1
                event_decision_counts[ev.get("decision", "")] += 1
                w.writerow({
                    "date": rec.get("date", ""),
                    "symbol": rec.get("symbol", ""),
                    "security_id": rec.get("security_id", ""),
                    "application_id": ev.get("application_id", ""),
                    "event_kind": ev.get("kind", ""),
                    "fiscal_year": ev.get("fiscal_year", ""),
                    "fy_plausible": ev.get("fy_plausible", ""),
                    "added_date": ev.get("added_date", ""),
                    "amounts": ev.get("amounts", ""),
                    "unit_verification": ev.get("unit_verification", ""),
                    "generic_corroboration": ev.get("generic_corroboration", ""),
                    "n_dates_extracted": ev.get("n_dates_extracted", ""),
                    "book_close_mentioned": ev.get("book_close_mentioned", ""),
                    "effective_mentioned": ev.get("effective_mentioned", ""),
                    "approval_language": ev.get("approval_language", ""),
                    "identity_mismatches": ev.get("identity_mismatches", ""),
                    "documents": ev.get("documents", ""),
                    "approval_status": ev.get("approval_status", ""),
                    "event_decision": ev.get("decision", ""),
                    "record_decision": rec.get("record_decision", ""),
                    "admitted_records": "0",
                })
    out = {
        "artifact": "agent10_ca_clearance_events",
        "generated": "2026-12-04",
        "admitted_records": 0,
        "status": "READY_FOR_INDEPENDENT_REVIEW",
        "records": len(records),
        "events": event_count,
        "event_kind_counts": dict(kind_counts),
        "event_decision_counts": dict(event_decision_counts),
        "record_decision_counts": dict(record_decision_counts),
        "semantics": ("VERIFIED_DISTRIBUTION_EVENT is a factual "
                      "distribution-event clearance only; it is not a "
                      "certified effective corporate action and does not "
                      "clear admission restrictions"),
        "input": {
            "path": str(CA_JSON.relative_to(ROOT)),
            "sha256": sha256_file(CA_JSON),
        },
        "output": {
            "path": str(CA_EVENTS_CSV.relative_to(ROOT)),
            "sha256": sha256_file(CA_EVENTS_CSV),
            "rows": event_count,
        },
        "restrictions": [
            "research_only; admitted_records=0",
            "unresolved merger ratios and identity restrictions preserved",
            "no filing association promoted to certified effective event",
        ],
    }
    CA_EVENTS_JSON.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    return out


def build_inputs_manifest(dedup_doc, ca_doc):
    producer_heads = {
        "agent1": {"pr": 85, "commit": "05eeadee",
                   "branch": "agent1/g11-g15-security-master",
                   "branch_head": "53eb0dad"},
        "agent2": {"repo": "nepse-elite-ai-scanner-pro", "pr": 558,
                   "commit": "77d06701", "consumed": False,
                   "note": ("OCR/financial evidence index bound via "
                            "Agent-4 handoff; no release partition "
                            "requires Agent-2 financial runtime rows")},
        "agent3": {"pr": 564, "commit": "203717ff",
                   "branch": "agent3/l5-historical-portfolio-validation"},
        "agent4": {"branch": "agent4/local-ocr-evidence-recovery",
                   "commit": "5ee68cc8", "consumed": True,
                   "note": ("p_agent4_agent2_ocr_handoff index bound as "
                            "CA/financial evidence; OCR text payloads "
                            "remain producer-side")},
        "agent5": {"pr": 83, "commit": "f3ef4208",
                   "branch": "agent5/p333-p340-broker-history-recovery"},
        "agent6": {"pr": 86, "commit": "756f4b80",
                   "branch": "agent6/historical-data-recovery",
                   "branch_head": "1fc525ce"},
        "agent7": {"pr": 79, "commit": "4deac474",
                   "branch": "agent7/l5-historical-intraday-qualification",
                   "note": "verified successor of 035db3c1"},
        "agent9": {"commit": "1aad9ca0",
                   "verified_successor": "8156ef95",
                   "note": "current-UTC PIT cutoff correction"},
        "agent10": {"pr": 89, "commit": "b4f47a1b",
                    "branch": "agent10/ca-factual-clearance",
                    "branch_head": "caf43aae"},
    }
    input_paths = [
        "evidence/g08_agent8_historical_price_handoff_2026-12-04.json",
        "evidence/g11_g15_security_master_acceptance_2026-12-04.json",
        "evidence/g12_effective_dated_security_master_2026-12-04.csv",
        "evidence/g12_effective_dated_security_master_2026-12-04.json",
        "evidence/g13_lifecycle_reassessment_2026-12-04.json",
        "evidence/agent6_nonuniverse_price_histories_2026-12-03.csv",
        "evidence/agent6_nonuniverse_history_provenance_2026-12-03.json",
        "evidence/agent6_chukul_historydata_recovered_ohlcv_2026-12-03.csv",
        "evidence/agent6_chukul_historydata_recovery_manifest_2026-12-03.json",
        "evidence/agent6_qualified_populations_agent8_2026-12-03.json",
        "evidence/agent6_ohlcv_v2_reconstructed_2026-12-03.csv",
        "evidence/agent6_ohlcv_v2_decimal_categories_2026-12-03.csv",
        "evidence/agent6_ohlcv_v2_source_bindings_2026-12-03.json",
        "evidence/agent6_ohlcv_v2_reconstruct_qualify_2026-12-03.json",
        "evidence/agent6_oddlot_investigation_2026-12-03.json",
        "evidence/agent6_nonuniverse_chart_coverage_2026-12-04.json",
        "evidence/p335_recovered_broker_daily_2026-12-03.csv.gz",
        "evidence/p324_t22_corrected_broker_daily_2026-12-03.csv",
        "evidence/p324_canonical_handoff_2026-12-03.json",
        "evidence/p346_broker_window_exact_2026-12-04.csv",
        "evidence/p346_window_validation_2026-12-04.json",
        "evidence/p346_restricted_window_matrix_2026-12-04.json",
        "evidence/p346_tolerance_only_reconciliation_2026-12-04.json",
        "evidence/p346_reproducibility_2026-12-04.json",
        "evidence/p346_agent8_bundle_handoff_2026-12-04.json",
        "evidence/p346_agent9_integration_handoff_2026-12-04.json",
        "evidence/p333_truncation_inventory_2026-12-03.csv",
        "evidence/p333_truncation_inventory_2026-12-03.json",
        "evidence/p334_source_completeness_2026-12-03.csv",
        "evidence/p334_source_completeness_2026-12-03.json",
        "evidence/p335_rebuild_checkpoint_2026-12-03.json",
        "evidence/p335_rebuild_summary_2026-12-03.json",
        "evidence/p336_sidecar_exact_reconciliation_2026-12-03.csv",
        "evidence/p336_sidecar_exact_reconciliation_2026-12-03.json",
        "evidence/p337_window_restrictions_2026-12-03.json",
        "evidence/p341_dual_source_adjudication_2026-12-03.csv",
        "evidence/p341_dual_source_adjudication_2026-12-03.json",
        "evidence/p342_residual_investigation_2026-12-03.json",
        "evidence/p343_ohlcv_coordination_2026-12-03.json",
        "evidence/p344_final_footprint_2026-12-03.json",
        "evidence/f07_final_acceptance_package.json",
        "evidence/t24_independent_candle_ref.json",
        "evidence/t17_intraday_manifest.json",
        "evidence/t17_candles_checkpoint.json",
        "evidence/captures/p_agent4_agent2_ocr_handoff_2026-12-03/"
        "handoff_index.json",
        "evidence/agent10_ca_clearance_2026-12-03.csv",
        "evidence/agent10_ca_clearance_2026-12-03.json",
        "evidence/agent10_ca_clearance_manifest_2026-12-03.json",
    ]
    inputs = {}
    for rel in input_paths:
        p = ROOT / rel
        if not p.exists():
            raise FileNotFoundError(rel)
        inputs[rel] = {"sha256": sha256_file(p)}

    p346_handoff = json.loads(
        (EVID / "p346_agent8_bundle_handoff_2026-12-04.json").read_text())
    emitted_partitions = {
        "p335_recovered_broker_daily": "broker_daily_p346",
        "p346_broker_window_exact": "broker_window_p346",
    }
    p346_candidates = {}
    for name, cand in sorted(
            (p346_handoff.get("payload_candidates") or {}).items()):
        rel = cand.get("path")
        p = ROOT / rel if rel else None
        present = bool(p and p.exists())
        actual = sha256_file(p) if present else None
        declared = cand.get("sha256")
        p346_candidates[name] = {
            "path": rel,
            "handoff_sha256": declared,
            "sha256": actual or declared,
            "present": present,
            "producer_committed": cand.get("committed"),
            "hash_verified": bool(present and (
                declared is None or actual == declared)),
            "integration": ("emitted_dataset_partition"
                            if name in emitted_partitions else
                            "external_release_asset"
                            if name == "p335_recovered_broker_symbol_daily"
                            else "bound_evidence_input"),
            "dataset_partition": emitted_partitions.get(name),
        }
    out = {
        "artifact": "final_unified_generation_inputs",
        "generated": "2026-12-04",
        "admitted_records": 0,
        "production_ai": "DISABLED",
        "production_buy": "DISABLED",
        "budget_usd": 0,
        "producer_heads": producer_heads,
        "inputs": inputs,
        "p346_payload_candidates": p346_candidates,
        "generated_artifacts": {
            "deduplicated_history": dedup_doc["output"],
            "deduplicated_history_manifest": {
                "path": str(OUT_JSON.relative_to(ROOT)),
                "sha256": sha256_file(OUT_JSON),
            },
            "ca_clearance_events": ca_doc["output"],
            "ca_clearance_events_manifest": {
                "path": str(CA_EVENTS_JSON.relative_to(ROOT)),
                "sha256": sha256_file(CA_EVENTS_JSON),
            },
        },
        "external_payloads": {
            "p335_recovered_broker_symbol_daily": {
                "path": "evidence/p335_recovered_broker_symbol_daily_2026-12-03.csv.gz",
                "sha256": "c0982a4ddf2e6d9084def22d4d952aece65f7ad9c2d28c94c6336b0c7fb89844",
                "committed": False,
                "distribution": "github_release_asset:p335-symbol-daily-archive",
                "payload_in_bundle": False,
                "note": "225MB producer payload bound by hash; not row-copied into the release bundle",
            },
        },
        "restrictions": [
            "rel-2026-12-04a remains frozen; this input set builds a new generation",
            "all new partitions are RESEARCH_ONLY; admitted_records=0",
            "no December 4 market data included unless separately validated",
            "SFCL/WNLB instrument-type conflicts, BENH quarantine, CA and suspension restrictions preserved",
            "p346 unresolved restricted dates propagate as missing_source_dates",
            "agent7 t17 SESSION/5m/15m/30m/60m candles emitted RESEARCH_ONLY; 1m remains unavailable",
            "agent4/agent2 OCR handoff bound as evidence index only; no financial rows promoted",
        ],
    }
    INPUTS_JSON.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    return out


def main():
    dedup_doc = build_deduplicated_history()
    ca_doc = build_ca_events()
    inputs_doc = build_inputs_manifest(dedup_doc, ca_doc)
    print(json.dumps({
        "dedup_rows": dedup_doc["deduplication"]["rows"],
        "dedup_symbols": dedup_doc["deduplication"]["symbols"],
        "dedup_dates": dedup_doc["deduplication"]["dates"],
        "ca_events": ca_doc["events"],
        "inputs_manifest": str(INPUTS_JSON.relative_to(ROOT)),
    }, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
