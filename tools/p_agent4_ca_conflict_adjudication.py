#!/usr/bin/env python3
"""Agent-4 T04 — adjudicate revised/conflicting CA proposals.

For every REVISED_OR_CONFLICTING_PROPOSAL group from
p_agent4_ca_reconciliation_2026-12-02.json, look for AGM application
records of the same symbol whose news_body declares the same fiscal
year. The agmNotice block carries the AGM-approved cashDividend /
bonusShare amounts — the closest thing to a final approved declaration
in the acquired evidence.

Classifications (never fabricate):
  FINAL_APPROVED_AT_AGM      — AGM amounts exactly match one proposal's
                               value set; that proposal index recorded.
  AGM_AMOUNTS_DIFFER         — AGM exists for the FY but matches no
                               proposal; conflict remains unresolved.
  NO_AGM_EVIDENCE            — no AGM record for that symbol+FY.
  SUPERSEDED_BY_LATER        — only for cancellation mentions: a later
                               same-symbol same-FY record exists.

Units remain percent-candidates; adjudication compares raw declared
values only — it does NOT normalize units.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
RECON = EV / "p_agent4_ca_reconciliation_2026-12-02.json"
NORM = EV / "p_agent4_ca_events_normalized_2026-12-02.jsonl"
OUT = EV / "p_agent4_ca_conflict_adjudication_2026-12-02.json"

FY_RE = re.compile(r"Fiscal Year:\s*(\d{4}-\d{4})")
BS_RE = re.compile(r"(\d{4})-(\d{4})")


def norm_fy(fy):
    """'2078-2079' BS or '2021-2022' AD -> canonical AD 'YYYY-YYYY'."""
    if not fy:
        return None
    m = BS_RE.search(str(fy))
    if not m:
        return None
    a, b = int(m.group(1)), int(m.group(2))
    if a >= 2000:  # already AD-ish or ambiguous; BS years are ~20xx too
        pass
    # BS fiscal years run mid-year; AD = BS - 57 for start year
    # 2078 -> 2021, 2079 -> 2022
    if a > 2050:
        return f"{a - 57}-{b - 57}"
    return f"{a}-{b}"


def proposal_values(rec):
    dn = rec.get("dividends_notice") or {}
    nf = rec.get("normalized_fields") or {}
    vals = {}
    for k in ("cash_dividend", "bonus_share", "right_share"):
        ck = {"cash_dividend": "cashDividend",
              "bonus_share": "bonusShare",
              "right_share": "rightShare"}[k]
        raw = nf.get(ck, {}).get("raw") if isinstance(
            nf.get(ck), dict) else nf.get(ck)
        vals[k] = raw if raw is not None else dn.get(ck)
    return vals


def main():
    recon = json.loads(RECON.read_text())
    # index normalized records
    by_key = {}   # (symbol, fy_canon, kind) -> [records]
    agm_by_sym = {}
    cancels = []
    with open(NORM) as f:
        for line in f:
            r = json.loads(line)
            sym = r.get("symbol")
            if not sym:
                continue
            if r.get("kind") == "agm":
                agm_by_sym.setdefault(sym, []).append(r)
            else:
                fyc = norm_fy(r.get("fy"))
                if fyc:
                    by_key.setdefault(
                        (sym, fyc, r.get("kind") or "dividend"),
                        []).append(r)
            if "cancel" in (r.get("news_headline") or "").lower():
                cancels.append(r)

    results = []
    counts = {}
    for g in recon.get("repeated", []):
        if g.get("classification") != "REVISED_OR_CONFLICTING_PROPOSAL":
            continue
        sym, fy_raw = g["symbol"], g["fy"]
        fyc = norm_fy(fy_raw)
        members = by_key.get((sym, fyc, "dividend"), [])
        # AGM candidates: same symbol, FY match via news_body or nearby
        # agm_date after last proposal added_date
        last_added = max((m.get("added_date") or "") for m in members) \
            if members else ""
        agm_hits = []
        for a in agm_by_sym.get(sym, []):
            body = a.get("news_body") or ""
            m = FY_RE.search(body)
            fy_ad = None
            if m:
                # body FY is BS '2081-2082'; norm_fy canonicalizes to AD
                fy_ad = norm_fy(m.group(1))
            # compare on canonical form
            if fy_ad and fy_ad == fyc:
                agm_hits.append(a)
            elif not m:
                # undated AGM: include if agm_date after last proposal
                sd = (a.get("stage_dates") or {})
                ad = sd.get("agm_date") or ""
                if ad and last_added and ad >= last_added[:10]:
                    agm_hits.append(a)
        verdict = {"symbol": sym, "fy": fy_raw, "fy_canonical": fyc,
                   "n_proposals": len(members),
                   "proposal_values": [proposal_values(m) for m in members],
                   "agm_evidence": [
                       {"agm_date": (a.get("stage_dates") or {}).get(
                           "agm_date"),
                        "book_close_date": (a.get("stage_dates") or {}).get(
                            "book_close_date"),
                        "cash_dividend": (a.get("agm_notice") or {}).get(
                            "cashDividend"),
                        "bonus_share": (a.get("agm_notice") or {}).get(
                            "bonusShare"),
                        "added_date": a.get("added_date"),
                        "source_sha256": a.get("source_sha256")}
                       for a in agm_hits]}
        if not agm_hits:
            verdict["classification"] = "NO_AGM_EVIDENCE"
        else:
            # compare AGM amounts to each proposal value set
            matched = []
            for a in agm_hits:
                an = a.get("agm_notice") or {}
                for i, pv in enumerate(verdict["proposal_values"]):
                    if (_num_eq(an.get("cashDividend"), pv.get(
                            "cash_dividend")) and
                            _num_eq(an.get("bonusShare"), pv.get(
                                "bonus_share"))):
                        matched.append({"proposal_index": i,
                                        "agm_date": (a.get(
                                            "stage_dates") or {}).get(
                                            "agm_date")})
            verdict["classification"] = (
                "FINAL_APPROVED_AT_AGM" if matched
                else "AGM_AMOUNTS_DIFFER")
            verdict["agm_matches"] = matched
        counts[verdict["classification"]] = \
            counts.get(verdict["classification"], 0) + 1
        results.append(verdict)

    # cancellations
    cancel_out = []
    for c in recon.get("cancellations", []):
        sym = c.get("symbol")
        later = []
        for (s, fyc, kind), recs in by_key.items():
            if s != sym:
                continue
            for r in recs:
                if (r.get("added_date") or "") > (c.get("added_date") or ""):
                    later.append({"fy": r.get("fy"),
                                  "added_date": r.get("added_date"),
                                  "headline": r.get("news_headline")})
        cancel_out.append({
            "symbol": sym, "headline": c.get("news_headline"),
            "added_date": c.get("added_date"),
            "classification": "SUPERSEDED_BY_LATER" if later
            else "CANCELLATION_UNRESOLVED",
            "later_records": len(later)})

    out = {
        "artifact": "p_agent4_ca_conflict_adjudication",
        "generated": "2026-12-02", "agent": 4,
        "groups_adjudicated": len(results),
        "classification_counts": counts,
        "cancellations": cancel_out,
        "results": results,
        "notes": "AGM-approved amounts are the strongest acquired "
                 "declaration evidence; units remain percent-candidates; "
                 "no ex-dates inferred; admitted_records=0.",
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, indent=1))
    print(json.dumps({"counts": counts, "cancels": cancel_out,
                      "out": str(OUT)}, indent=1))


def norm_fy_ad(s):
    m = re.match(r"(\d{4})-(\d{4})", str(s))
    return f"{m.group(1)}-{m.group(2)}" if m else None


def _num_eq(a, b):
    try:
        return abs(float(a) - float(b)) < 1e-9
    except (TypeError, ValueError):
        return a == b and a is not None


def _fy_of(rec):
    return rec.get("fy") or ""


if __name__ == "__main__":
    main()
