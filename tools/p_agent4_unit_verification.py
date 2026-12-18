#!/usr/bin/env python3
"""Agent-4: per-symbol distribution unit verification.

For every symbol that has BOTH (a) NEPSE-app dividend/agm filings
with cashDividend/bonusShare/rightShare fields and (b) OCR'd notice
text mentioning /लाभांश percentages, extract the OCR percentage
figures and compare against the app values to test the unit
hypothesis per symbol — units are NOT assumed universal.

Matching is per (symbol, fiscal_year-ish): app fyNameNepali
(2077-2078 style) vs notice text FY mentions. Ambiguous matches are
kept as candidates, never forced.

Emits evidence/p_agent4_unit_verification_2026-12-03.json
admitted_records=0.
"""
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
RECS = EV / "p_agent4_nepse_app_ca_records_2026-12-02.jsonl"
CAREGR = EV / "p_agent4_ca_notice_ocr_register_2026-12-03.json"
CAIDX = EV / "p_agent4_ocr_ca_notices_index_2026-12-03.json"
CAOCR = EV / "captures" / "p_agent4_ocr_ca_notices_2026-12-03"
OUT = EV / "p_agent4_unit_verification_2026-12-03.json"

DEV = str.maketrans("०१२३४५६७८९", "0123456789")
# Devanagari/ASCII percent figures near bonus/dividend keywords
PCT_BONUS = re.compile(
    r"([०-९\d][०-९\d,.]*)\s*(?:प्रतिशत|%)?\s*"
    r"(?:बोनस|bonus)", re.I)
PCT_DIV = re.compile(
    r"(?:नगद\s*)?(?:लाभांश|dividend)[^\n]{0,30}?"
    r"([०-९\d][०-९\d,.]*)\s*(?:प्रतिशत|%)", re.I)
FY_RE = re.compile(r"(२०\d{2}|20\d{2})\s*[-/]\s*(२०\d{2}|20\d{2})")


def norm_num(s):
    t = s.translate(DEV).replace(",", "").replace("।", "").strip()
    try:
        return float(t)
    except ValueError:
        return None


def main():
    # app ratios per symbol
    app = defaultdict(list)
    for line in RECS.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("kind") != "dividend":
            continue
        dn = r.get("dividends_notice") or {}
        an = r.get("agm_notice") or {}
        ratios = {}
        for src, n in (("dividends_notice", dn), ("agm_notice", an)):
            if isinstance(n, dict):
                for f in ("cashDividend", "bonusShare", "rightShare"):
                    v = n.get(f)
                    if v:
                        ratios[f"{src}.{f}"] = v
        if not ratios:
            continue
        fy = (dn.get("fyNameNepali") or "").replace("-", "/")
        app[r["symbol"]].append({
            "symbol": r["symbol"],
            "application_id": r.get("application_id"),
            "added_date": r.get("added_date"),
            "fy": fy or None,
            "ratios": ratios,
            "source_sha256": r.get("source_sha256"),
        })

    # OCR notice texts per symbol
    reg = {d["capture_id"]: d for d in
           json.loads(CAREGR.read_text())["documents"]}
    cidx = json.loads(CAIDX.read_text())
    sym_docs = defaultdict(list)
    for cid, d in reg.items():
        if cidx["documents"].get(cid, {}).get("status") != "done":
            continue
        for ref in d.get("referenced_by", []):
            sym_docs[ref[0]].append(cid)

    ocr_text = {}
    for sym, cids in sym_docs.items():
        parts = []
        for cid in cids:
            od = CAOCR / cid
            for t in sorted(od.glob("page-*.txt")):
                parts.append(t.read_text(errors="replace"))
        ocr_text[sym] = "\n".join(parts)

    results = []
    for sym, filings in app.items():
        text = ocr_text.get(sym)
        if not text:
            continue
        bonus_pcts = sorted({norm_num(m.group(1))
                             for m in PCT_BONUS.finditer(text)
                             if norm_num(m.group(1)) is not None})
        div_pcts = sorted({norm_num(m.group(1))
                           for m in PCT_DIV.finditer(text)
                           if norm_num(m.group(1)) is not None})
        fys = sorted({tuple(int(x.translate(DEV)) for x in m.groups())
                      for m in FY_RE.finditer(text)})
        for f in filings:
            r = dict(f)
            # unit tests: does any app value match an OCR pct directly?
            bonus_vals = [v for k, v in r["ratios"].items()
                          if "bonusShare" in k]
            div_vals = [v for k, v in r["ratios"].items()
                        if "cashDividend" in k]
            r["unit_checks"] = {
                "bonusShare_values": bonus_vals,
                "cashDividend_values": div_vals,
                "ocr_bonus_percents_found": bonus_pcts[:20],
                "ocr_dividend_percents_found": div_pcts[:20],
                "bonus_direct_pct_match": any(
                    any(abs(b - p) < 0.01 for p in bonus_pcts)
                    for b in bonus_vals),
                "bonus_x100_pct_match": any(
                    any(abs(b * 100 - p) < 1.0 for p in bonus_pcts)
                    for b in bonus_vals),
                "div_direct_pct_match": any(
                    any(abs(dv - p) < 0.01 for p in div_pcts)
                    for dv in div_vals),
            }
            results.append(r)

    out = {
        "artifact": "p_agent4_unit_verification",
        "generated": "2026-12-03", "agent": 4,
        "task": "per-symbol distribution unit verification",
        "method": "app ratios vs OCR'd notice percentages; "
                  "bonusShare tested as direct-percent AND x100 "
                  "(shares-per-share) hypotheses per filing",
        "filings_compared": len(results),
        "symbols_compared": len({r.get("symbol") for r in results}),
        "results": results,
        "semantics": "match flags are candidate evidence only; OCR "
                     "percent extraction is noisy — page review "
                     "required before unit is certified per symbol.",
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False))
    print("filings compared:", len(results))


if __name__ == "__main__":
    main()
