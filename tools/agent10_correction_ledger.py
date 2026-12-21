"""Agent 10 — authoritative deduplicated correction-request ledger.

Merges every correction-candidate population into one ledger keyed by
(symbol, trade_date, affected_field). Review-only: every request carries
admission_status=PROPOSED_REPAIR_PENDING_RELEASE_GATE; nothing is
applied without authenticated release-gate approval.

Populations merged:
  open_field_repair_archive      official-confirmed ATO open repairs
  revalidated221_sharehub        ledger high<low corruption repairs
  ledger_anomaly_repair          exception-ledger anomaly repairs
  sypnl_close_suspect            SYPNL 2026-01-14 close (shared w/ Agent 1)
  chl_chukul                    CHL 2019-05-05 H/L corruption (same-lineage)
  revalidated232_official       official-confirmed open diffs
  fail72_verified_fields        FAIL-72 verified field candidates
  ato_repair_candidates_chukul  chukul-lineage open proposals

Exclusions (documented, zero requests emitted):
  - 2,386 genuine-conflict keys: in-window adjudication sided with
    archive; floorsheet rows are proxy artifacts, not verified
    replacements.
  - 3,125 genuine-anomaly keys: same basis; pre-window rows lack
    replacement evidence.
  - 168 AHPC pre-2015 residuals: out of production scope (>=2015-01-01),
    preserved as reference; the 7 in-scope rows are already inside
    revalidated221_sharehub.
"""
import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
STAMP = "2026-12-02"
SRC_STAMP = "2026-11-29"

REQ_FIELDS = ["security_id", "symbol", "trade_date", "affected_field",
              "original_value", "proposed_value", "price_basis",
              "original_source_hash", "replacement_source_hash",
              "source_row_ref", "source_lineage", "chronology_status",
              "corporate_action_restrictions", "lifecycle_eligibility",
              "correction_rationale", "confidence", "admission_status",
              "population", "sources"]

_CONF_ORDER = {"LOW_SAME_LINEAGE": 0, "MEDIUM_FLOORSHEET_PROXY": 1,
               "MEDIUM_SINGLE_INDEPENDENT": 2, "MEDIUM_OFFICIAL_HLC_ONLY": 3,
               "VERIFIED_FIELD_LEVEL": 4, "HIGH_TWO_SOURCE_AGREE": 5,
               "HIGH_OFFICIAL_PRIMARY": 6}


def _scope(date):
    return ("in_scope_2015plus" if date >= "2015-01-01"
            else "pre_2015_reference")


def _chronology(date):
    return "session_verified" if date >= "2015-01-01" else "pre_2015_reference"


def build():
    reqs = {}

    def add(key, **kw):
        pop = kw.get("population", "")
        if key in reqs:
            cur = reqs[key]
            cur["correction_rationale"] += " | DUPLICATE_MERGED"
            if pop and pop not in cur["sources"]:
                cur["sources"].append(pop)
            if _CONF_ORDER.get(kw.get("confidence", ""), 0) > \
               _CONF_ORDER.get(cur["confidence"], 0):
                cur["confidence"] = kw["confidence"]
        else:
            kw["sources"] = [pop]
            reqs[key] = kw

    # 1. official-confirmed ATO open repairs
    for r in csv.DictReader((EVID / f"open_field_repair_archive_{SRC_STAMP}.csv").open()):
        add((r["symbol"], r["date"], "open"),
            security_id="", symbol=r["symbol"], trade_date=r["date"],
            affected_field="open", original_value=r["archive_open"],
            proposed_value=r["proposed_open"], price_basis=r["price_basis"],
            original_source_hash="", replacement_source_hash=r["response_sha256"],
            source_row_ref=f"{r['source_set']}:{r['symbol']}:{r['date']}",
            source_lineage="NEPSE_OFFICIAL_PRICE_VOLUME_HISTORY",
            chronology_status="session_verified",
            corporate_action_restrictions="none_known",
            lifecycle_eligibility=_scope(r["date"]),
            correction_rationale=(f"ATO open-carry: archive open={r['archive_open']} "
                                  f"vs official open={r['official_open']} "
                                  f"(prev close {r['official_prev_close']})"),
            confidence="HIGH_OFFICIAL_PRIMARY",
            admission_status="PROPOSED_REPAIR_PENDING_RELEASE_GATE",
            population="open_field_repair_archive")

    # 2. ShareHub ledger high<low corruption repairs
    d = json.loads((EVID / f"revalidated221_ledger_corruption_sharehub_repairs_{SRC_STAMP}.json").read_text())
    for r in d["repair_candidates"]:
        lo, lh, ll, lc = r["ledger_ohlc"]
        so, shh, sl, sc = r["sharehub_ohlc"]
        for f, orig, prop in (("open", lo, so), ("high", lh, shh),
                              ("low", ll, sl), ("close", lc, sc)):
            if abs(orig - prop) > 0.51:
                add((r["symbol"], r["date"], f),
                    security_id="", symbol=r["symbol"], trade_date=r["date"],
                    affected_field=f, original_value=str(orig),
                    proposed_value=str(prop), price_basis="unadjusted",
                    original_source_hash="", replacement_source_hash="",
                    source_row_ref=f"sharehub_fail72/{r['symbol']}_all.json#{r['date']}",
                    source_lineage="SHAREHUB_PRICE_HISTORY",
                    chronology_status=_chronology(r["date"]),
                    corporate_action_restrictions="none_known",
                    lifecycle_eligibility=_scope(r["date"]),
                    correction_rationale=("ledger high<low invalid geometry; "
                                          "ShareHub independent publisher supplies "
                                          "plausible field"),
                    confidence="MEDIUM_SINGLE_INDEPENDENT",
                    admission_status="PROPOSED_REPAIR_PENDING_RELEASE_GATE",
                    population="revalidated221_sharehub")

    # 3. exception-ledger anomaly repairs
    for r in csv.DictReader((EVID / f"ledger_anomaly_repair_candidates_{SRC_STAMP}.csv").open()):
        lo = r["ledger_ohlc"].split("/")
        po = r["proposed_ohlc"].split("/")
        for i, f in enumerate(("open", "high", "low", "close")):
            if lo[i] != po[i]:
                add((r["symbol"], r["trade_date"], f),
                    security_id="", symbol=r["symbol"], trade_date=r["trade_date"],
                    affected_field=f, original_value=lo[i], proposed_value=po[i],
                    price_basis="unadjusted", original_source_hash="",
                    replacement_source_hash="",
                    source_row_ref=f"{r['archive_source']}:{r['symbol']}:{r['trade_date']}",
                    source_lineage=r["archive_source"].upper(),
                    chronology_status=_chronology(r["trade_date"]),
                    corporate_action_restrictions="none_known",
                    lifecycle_eligibility=_scope(r["trade_date"]),
                    correction_rationale=(f"ledger anomaly: fields_differing="
                                          f"{r['fields_differing']} vs "
                                          f"floorsheet_hl={r['floorsheet_hl']}"),
                    confidence="MEDIUM_FLOORSHEET_PROXY",
                    admission_status="PROPOSED_REPAIR_PENDING_RELEASE_GATE",
                    population="ledger_anomaly_repair")

    # 4. SYPNL close suspect (single shared request, Agent 1 coordination)
    add(("SYPNL", "2026-01-14", "close"),
        security_id="9303", symbol="SYPNL", trade_date="2026-01-14",
        affected_field="close", original_value="1383.0", proposed_value="1385.0",
        price_basis="raw", original_source_hash="", replacement_source_hash="",
        source_row_ref="daily-security-prices/2025-12_2026-11-batch01/2026-01-14-parsed-response.json#SYPNL",
        source_lineage="NEPSE_OFFICIAL_DAILY_SECURITY_PRICES+FLOORSHEET_AGREE",
        chronology_status="session_verified", corporate_action_restrictions="none_known",
        lifecycle_eligibility="in_scope_2015plus",
        correction_rationale=("OHLCV volume identical; only archive close differs by 2 NPR; "
                              "official+floorsheet agree on 1385"),
        confidence="HIGH_TWO_SOURCE_AGREE",
        admission_status="PROPOSED_REPAIR_PENDING_RELEASE_GATE",
        population="sypnl_close_suspect")

    # 5. CHL same-lineage H/L check
    chl = json.loads((EVID / f"chl_review_items_chukul_adjudication_{SRC_STAMP}.json").read_text())
    for r in chl["rows"]:
        if r["verdict"] != "LEDGER_HL_CORRUPT_PROPOSED_REPAIR":
            continue
        lo, lh, ll, lc = r["ledger"]
        co, chh, cl, cc, _cv = r["chukul"]
        for f, orig, prop in (("open", lo, co), ("high", lh, chh),
                              ("low", ll, cl), ("close", lc, cc)):
            if abs(orig - prop) > 0.51:
                add(("CHL", r["date"], f),
                    security_id="", symbol="CHL", trade_date=r["date"],
                    affected_field=f, original_value=str(orig), proposed_value=str(prop),
                    price_basis="unadjusted", original_source_hash="",
                    replacement_source_hash="",
                    source_row_ref=f"chukul_historydata/CHL.json#{r['date']}",
                    source_lineage="CHUKUL_SAME_LINEAGE_CHECK",
                    chronology_status="session_verified",
                    corporate_action_restrictions="none_known",
                    lifecycle_eligibility="in_scope_2015plus",
                    correction_rationale=("ledger high<low impossible; chukul same-lineage "
                                          "check (NOT independent)"),
                    confidence="LOW_SAME_LINEAGE",
                    admission_status="PROPOSED_REPAIR_PENDING_RELEASE_GATE",
                    population="chl_chukul")

    # 6. official-confirmed open diffs
    for r in csv.DictReader((EVID / f"revalidated232_inwindow_official_adjudication_{SRC_STAMP}.csv").open()):
        add((r["symbol"], r["date"], "open"),
            security_id="", symbol=r["symbol"], trade_date=r["date"],
            affected_field="open", original_value=r["ledger_open"],
            proposed_value=r["official_open"], price_basis="unadjusted",
            original_source_hash="", replacement_source_hash="",
            source_row_ref=f"daily-security-prices#{r['symbol']}:{r['date']}",
            source_lineage="NEPSE_OFFICIAL_DAILY_SECURITY_PRICES",
            chronology_status="session_verified",
            corporate_action_restrictions="none_known",
            lifecycle_eligibility="in_scope_2015plus",
            correction_rationale=("official confirms H/L/C; open diff consistent with "
                                  "ATO open-carry hypothesis"),
            confidence="MEDIUM_OFFICIAL_HLC_ONLY",
            admission_status="PROPOSED_REPAIR_PENDING_RELEASE_GATE",
            population="revalidated232_official")

    # 7. FAIL-72 verified field candidates
    for r in csv.DictReader((EVID / f"final_72_resolution_2026-11-29/verified_field_candidates.csv").open()):
        add((r["symbol"], r["trading_date"], r["field"]),
            security_id="", symbol=r["symbol"], trade_date=r["trading_date"],
            affected_field=r["field"], original_value="", proposed_value=r["value"],
            price_basis=r["price_basis"], original_source_hash="",
            replacement_source_hash="",
            source_row_ref=f"final_72_resolution#{r['symbol']}:{r['trading_date']}",
            source_lineage=r["source_group"].upper(),
            chronology_status=_chronology(r["trading_date"]),
            corporate_action_restrictions="none_known",
            lifecycle_eligibility=_scope(r["trading_date"]),
            correction_rationale="FAIL-72 verified field candidate",
            confidence="VERIFIED_FIELD_LEVEL",
            admission_status="PROPOSED_REPAIR_PENDING_RELEASE_GATE",
            population="fail72_verified_fields")

    # 8. chukul-lineage ATO open proposals (565)
    for r in csv.DictReader((EVID / f"ato_repair_candidates_chukul_{SRC_STAMP}.csv").open()):
        add((r["symbol"], r["date"], "open"),
            security_id="", symbol=r["symbol"], trade_date=r["date"],
            affected_field="open", original_value=r["ledger_open"],
            proposed_value=r["proposed_open"], price_basis="unadjusted",
            original_source_hash="", replacement_source_hash="",
            source_row_ref=f"chukul:{r['symbol']}:{r['date']}",
            source_lineage="CHUKUL_SAME_LINEAGE_CHECK",
            chronology_status=_chronology(r["date"]),
            corporate_action_restrictions="none_known",
            lifecycle_eligibility=_scope(r["date"]),
            correction_rationale=(f"ATO open proposal vs chukul "
                                  f"(ledger_open={r['ledger_open']} "
                                  f"chukul_open={r['chukul_open']} "
                                  f"proposed={r['proposed_open']})"),
            confidence="LOW_SAME_LINEAGE",
            admission_status="PROPOSED_REPAIR_PENDING_RELEASE_GATE",
            population="ato_repair_candidates_chukul")

    return list(reqs.values())


def main():
    out = build()
    by_pop = Counter(r["population"] for r in out)
    by_conf = Counter(r["confidence"] for r in out)
    csv_path = EVID / f"agent10_correction_request_ledger_{STAMP}.csv"
    with csv_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=REQ_FIELDS)
        w.writeheader()
        for r in sorted(out, key=lambda x: (x["symbol"], x["trade_date"],
                                            x["affected_field"])):
            w.writerow(r)
    meta = {
        "artifact": "agent10_correction_request_ledger_2026-12-02",
        "requests": len(out),
        "by_population": dict(by_pop),
        "by_confidence": dict(by_conf),
        "dedupe": ("key=(symbol,trade_date,affected_field); duplicates merged, "
                   "confidence upgraded to strongest, sources tracked"),
        "exclusions": ("2,386 genuine-conflict + 3,125 genuine-anomaly keys emit "
                       "zero requests: in-window adjudications sided with archive; "
                       "floorsheet rows are proxy artifacts not verified "
                       "replacements; pre-window rows lack replacement evidence. "
                       "168 AHPC pre-2015 residuals out of scope, preserved."),
        "gates": ("all admission_status=PROPOSED_REPAIR_PENDING_RELEASE_GATE; "
                  "no correction applied; release-gate signature required; "
                  "SYPNL single shared request preserved for Agent 1"),
        "admitted_records": 0,
    }
    (EVID / "agent10_correction_request_ledger_2026-12-02.json").write_text(
        json.dumps(meta, indent=1))
    print(json.dumps({"requests": len(out), "by_population": dict(by_pop),
                      "by_confidence": dict(by_conf)}, indent=1))


if __name__ == "__main__":
    main()
