#!/usr/bin/env python3
"""Agent 10 — CA certification closure registers (T01/T03/T05).

Consumes the factual-clearance ledger
(`agent10_ca_clearance_2026-12-03.json`) plus Agent 4 @e76bf088
inputs and emits three review-only registers:

  T01  agent10_ca_certification_register — one row per
       VERIFIED_DISTRIBUTION_EVENT record with a full factual
       checklist (identity, action type, amounts + normalized
       units, fiscal period, approval status, book-close /
       effective mentions, source sha256s, superseded check,
       adjustment eligibility). Factual verification is kept
       strictly separate from admission eligibility — every row
       is NOT_ADMISSION_CANDIDATE until Agent 1/owner approval.

  T03  agent10_ca_discrepancy_register — field-level discrepancy
       rows for PARTIALLY_CORROBORATED records: which declared
       fields failed unit verification, generic-corroboration
       status, priority (records whose events carry nonzero
       distribution amounts are price-adjustment relevant).
       Unresolved fields stay QUARANTINED.

  T05  agent10_ca_zero_distribution_review — every
       ZERO_DISTRIBUTION_EVENT is audited: Agent 10 clearance
       found ALL of them carry empty amount dicts (no declared
       distribution fields), i.e. missing source values, NOT
       explicit zeros. Disposition NO_DISTRIBUTION_FIELDS_DECLARED
       — never a verified zero.

All outputs carry admitted_records=0.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "evidence"
WS = EVID / "agent10_ca_workspace"
STAMP = "2026-12-03"
ADMITTED = 0


def load_clearance():
    return json.loads(
        (EVID / f"agent10_ca_clearance_{STAMP}.json").read_text())


def iter_events(rec):
    return json.loads(rec["events"])


def certification_register(clr):
    """T01 — per-record factual checklist for verified records."""
    rows = []
    for r in clr["records"]:
        if r["record_decision"] != "VERIFIED_DISTRIBUTION_EVENT":
            continue
        evs = [e for e in iter_events(r)
               if e["decision"] == "VERIFIED_DISTRIBUTION_EVENT"]
        app_ids = {e["application_id"] for e in evs}
        doc_shas = set()
        identity_ok = True
        book_close = effective = approval_lang = False
        units_all = {}
        amounts_all = {}
        fy_set = set()
        n_dates = 0
        for e in evs:
            fy_set.add(e["fiscal_year"])
            amounts_all.update(json.loads(e["amounts"]))
            units_all.update(json.loads(e["unit_verification"]))
            book_close |= e["book_close_mentioned"]
            effective |= e["effective_mentioned"]
            approval_lang |= bool(json.loads(e["approval_language"]))
            n_dates += e["n_dates_extracted"]
            for d in json.loads(e["documents"]):
                if d.get("sha256"):
                    doc_shas.add(d["sha256"])
                if d.get("doc_symbol") and r["symbol"] and \
                        d["doc_symbol"] != r["symbol"]:
                    identity_ok = False
        rows.append({
            "date": r["date"], "symbol": r["symbol"],
            "security_id": r["security_id"],
            "p355_class": r.get("p355_class"),
            "match_class": r.get("match_class"),
            "n_verified_events": len(evs),
            "distinct_application_ids": len(app_ids),
            "superseded_conflict":
                "NO" if len(app_ids) <= 1 else "REVIEW",
            "fiscal_years": "|".join(sorted(x for x in fy_set if x)),
            "fy_plausible": all(
                e["fy_plausible"] for e in evs),
            "instrument_identity_verified":
                "YES" if identity_ok else "REVIEW",
            "action_types": "|".join(sorted(
                {e["kind"] for e in evs if e.get("kind")})),
            "declared_amounts": json.dumps(
                amounts_all, ensure_ascii=False),
            "normalized_units": json.dumps(
                units_all, ensure_ascii=False),
            "approval_status": "DECLARED_UNATTESTED",
            "approval_language_in_notice":
                "YES" if approval_lang else "NO",
            "book_close_mentioned":
                "YES" if book_close else "NO",
            "effective_mentioned":
                "YES" if effective else "NO",
            "dates_extracted_total": n_dates,
            "source_doc_sha256": "|".join(sorted(doc_shas)),
            "adjustment_eligibility":
                "NOT_ELIGIBLE_PENDING_OWNER_APPROVAL",
            "admission_eligibility":
                "NOT_ADMISSION_CANDIDATE",
            "factual_verification":
                "FACTUALLY_VERIFIED_EVENT",
            "admitted_records": ADMITTED,
        })
    return rows


def discrepancy_register(clr):
    """T03 — field-level discrepancies for partial records."""
    rows = []
    for r in clr["records"]:
        if r["record_decision"] != \
                "PARTIALLY_CORROBORATED_EVENT":
            continue
        evs = iter_events(r)
        unverified = Counter()
        verified = Counter()
        for e in evs:
            if e["decision"] != \
                    "PARTIALLY_CORROBORATED_EVENT":
                continue
            for f, u in json.loads(
                    e["unit_verification"]).items():
                (verified if u["unit"] != "unverified"
                 else unverified)[f] += 1
        has_amounts = any(
            json.loads(e["amounts"]) for e in evs
            if isinstance(json.loads(e["amounts"]), dict))
        # price-adjustment relevance: any nonzero declared amount
        nonzero = any(
            any(isinstance(v, (int, float)) and v
                for v in (json.loads(e["amounts"]) or {})
                .values())
            for e in evs)
        for field, cnt in unverified.items():
            rows.append({
                "date": r["date"], "symbol": r["symbol"],
                "security_id": r["security_id"],
                "unverified_field": field,
                "unverified_event_count": cnt,
                "verified_field_counts":
                    json.dumps(dict(verified)),
                "declared_nonzero_amounts":
                    "YES" if nonzero else "NO",
                "price_adjustment_relevant":
                    "HIGH" if nonzero else "LOW",
                "discrepancy_class":
                    "AMOUNT_NOT_IN_OCR_OR_UNIT_AMBIGUOUS",
                "disposition": "QUARANTINED_FIELD_UNVERIFIED",
                "admitted_records": ADMITTED,
            })
        if not unverified:
            rows.append({
                "date": r["date"], "symbol": r["symbol"],
                "security_id": r["security_id"],
                "unverified_field": "(event-level)",
                "unverified_event_count": 0,
                "verified_field_counts":
                    json.dumps(dict(verified)),
                "declared_nonzero_amounts":
                    "YES" if nonzero else "NO",
                "price_adjustment_relevant":
                    "HIGH" if nonzero else "LOW",
                "discrepancy_class":
                    "EVENT_PARTIAL_NO_FIELD_ATTRIBUTION",
                "disposition": "QUARANTINED_EVENT_PARTIAL",
                "admitted_records": ADMITTED,
            })
    return rows


def zero_distribution_review(clr):
    """T05 — audit every zero-tier event: explicit zero vs missing."""
    rows = []
    for r in clr["records"]:
        if r["record_decision"] != "ZERO_DISTRIBUTION_EVENT":
            continue
        for e in iter_events(r):
            if e["decision"] != "ZERO_DISTRIBUTION_EVENT":
                continue
            amounts = json.loads(e["amounts"]) or {}
            numeric = {k: v for k, v in amounts.items()
                       if isinstance(v, (int, float))}
            if not numeric:
                klass = "NO_DISTRIBUTION_FIELDS_DECLARED"
                disp = ("NOT_A_VERIFIED_ZERO — source carries no "
                        "distribution fields; missing evidence "
                        "must not become zero")
            elif all(v == 0 for v in numeric.values()):
                klass = "EXPLICIT_ZERO_DECLARED"
                disp = ("EXPLICIT_ZERO — still requires notice "
                        "image confirmation before use")
            else:
                klass = "MIXED_OR_NONZERO_ANOMALY"
                disp = "REVIEW_REQUIRED"
            rows.append({
                "date": r["date"], "symbol": r["symbol"],
                "security_id": r["security_id"],
                "application_id": e["application_id"],
                "kind": e.get("kind"),
                "fiscal_year": e["fiscal_year"],
                "amount_fields_present":
                    "|".join(sorted(amounts)),
                "numeric_field_count": len(numeric),
                "zero_class": klass,
                "disposition": disp,
                "documents": e["documents"],
                "admitted_records": ADMITTED,
            })
    return rows


def write_csv(path, rows, fields):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.parse_args()
    clr = load_clearance()

    cert = certification_register(clr)
    disc = discrepancy_register(clr)
    zero = zero_distribution_review(clr)

    cert_fields = list(cert[0].keys()) if cert else []
    disc_fields = list(disc[0].keys()) if disc else []
    zero_fields = list(zero[0].keys()) if zero else []

    write_csv(EVID / f"agent10_ca_certification_register"
              f"_{STAMP}.csv", cert, cert_fields)
    write_csv(EVID / f"agent10_ca_discrepancy_register"
              f"_{STAMP}.csv", disc, disc_fields)
    write_csv(EVID / f"agent10_ca_zero_distribution_review"
              f"_{STAMP}.csv", zero, zero_fields)

    summary = {
        "artifact": "agent10_ca_certification_closure",
        "generated": STAMP, "agent": 10,
        "upstream": {"agent4_head": "e76bf088",
                     "clearance":
                         "agent10_ca_clearance_2026-12-03"},
        "t02_incremental": {
            "clearance_event_tiers":
                clr["event_tiers"],
            "clearance_record_tiers":
                clr["record_tiers"],
            "note": ("Agent 4 @eaefd03a: app-CA OCR complete "
                     "(701 unique payloads, PENDING_OCR tier "
                     "eliminated); VERIFIED records rose 86->155, "
                     "PARTIAL 333->464 records."),
        },
        "t01_certification": {
            "records": len(cert),
            "all_single_application_id": all(
                r["distinct_application_ids"] == 1
                for r in cert),
            "identity_verified": sum(
                1 for r in cert
                if r["instrument_identity_verified"] == "YES"),
            "approval_language_present": sum(
                1 for r in cert
                if r["approval_language_in_notice"] == "YES"),
            "book_close_mentioned": sum(
                1 for r in cert
                if r["book_close_mentioned"] == "YES"),
            "effective_mentioned": sum(
                1 for r in cert
                if r["effective_mentioned"] == "YES"),
        },
        "t03_discrepancies": {
            "rows": len(disc),
            "by_field": dict(Counter(
                r["unverified_field"] for r in disc)),
            "high_priority_rows": sum(
                1 for r in disc
                if r["price_adjustment_relevant"] == "HIGH"),
        },
        "t05_zero_review": {
            "events": len(zero),
            "by_class": dict(Counter(
                r["zero_class"] for r in zero)),
            "verified_zeros": sum(
                1 for r in zero
                if r["zero_class"] == "EXPLICIT_ZERO_DECLARED"),
        },
        "t04_merger": {
            "nimb": ("SINGLE_SOURCE_UNVERIFIED — acquirer "
                     "direction verified (NIBL company no.5 "
                     "absorbs Mega company no.1229, doc 57555 p3); "
                     "NRB letter 56523 states ratio १:०.१० in "
                     "order 'नइब र मेगा' (NIBL first) but whether "
                     "1 NIBL↔0.10 Mega or 1 Mega→0.10 NIMB and "
                     "scheme-document terms remain unresolved. "
                     "Do NOT use for adjustment."),
            "klbsl_66007": ("NEEDS_IMAGE_REVIEW — dual-engine "
                            "OCR (tesseract + Apple Vision) both "
                            "fail on all dates; scan degradation "
                            "confirmed. MOU doc 64670 verified: "
                            "BS 2080/04/09 signing, letter "
                            "2080/04/10."),
            "gmfil": ("UNRESOLVED_PENDING_PAGE_REVIEW — "
                      "arithmetic cross-check: revised bonus "
                      "रु.६,१७,७६,००० on ~950.4M paid-up "
                      "≈6.5% consistent with app 6.5 direct; "
                      "proposal ~70% vs app 7.0 ambiguity "
                      "persists."),
        },
        "admitted_records": ADMITTED,
    }
    (EVID / f"agent10_ca_certification_closure"
     f"_{STAMP}.json").write_text(
        json.dumps(summary, indent=1, ensure_ascii=False))

    for name, rows in (("certification_register", cert),
                       ("discrepancy_register", disc),
                       ("zero_distribution_review", zero)):
        obj = {"artifact": f"agent10_ca_{name}",
               "generated": STAMP, "agent": 10,
               "rows": rows,
               "admitted_records": ADMITTED}
        (EVID / f"agent10_ca_{name}_{STAMP}.json").write_text(
            json.dumps(obj, indent=1, ensure_ascii=False))

    print(json.dumps({k: v for k, v in summary.items()
                      if k.startswith("t0")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
