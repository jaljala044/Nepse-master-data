"""P9 — corporate actions dataset from zeuton adjustment strings.

zeuton nepse_prices.csv carries a per-row `adjustments` text field
repeating a symbol's full corporate-action history, e.g.
"10.0% bonus (2069/2070); right 2:1 @ 100.0; 33.0% bonus (2071/2072)".

Emit one row per (symbol, clause): parsed action_type, raw detail,
BS-year label kept verbatim (Nepali FY convention unresolved — do NOT
convert to Gregorian here). Unparseable clauses -> OTHER with raw text.

Review-only; status UNVERIFIED_SOURCE_ONLY (zeuton-derived, not yet
cross-checked against official corporate-action notices).
"""
import csv
import json
import re
from collections import Counter
from pathlib import Path

SRC = Path("data/staging/zeuton/nepse_prices.csv")
OUT_CSV = Path("verified/corporate_actions/corporate_actions_zeuton.csv")
OUT_JSON = Path("reports/corporate_actions_zeuton_summary.json")

BONUS_RE = re.compile(r"^([\d.]+)%\s*bonus\s*\((\d{4})/(\d{4})\)$", re.I)
RIGHT_RE = re.compile(
    r"^right\s+([\d.]+):([\d.]+)\s*@\s*([\d.]+)$", re.I)
SPLIT_RE = re.compile(r";\s*")


def classify(clause):
    c = clause.strip()
    m = BONUS_RE.match(c)
    if m:
        return ("BONUS_ISSUE", m.group(1),
                f"{m.group(2)}/{m.group(3)}", c)
    m = RIGHT_RE.match(c)
    if m:
        return ("RIGHT_ISSUE", f"{m.group(1)}:{m.group(2)} @ {m.group(3)}",
                "", c)
    return ("OTHER", "", "", c)


def main():
    seen = set()
    n_rows = n_symbols = n_actions = n_other = 0
    types = Counter()
    with open(SRC, newline="", encoding="utf-8-sig", errors="replace") as f, \
            open(OUT_CSV, "w", newline="", encoding="utf-8") as out:
        w = csv.writer(out)
        w.writerow(["symbol", "action_type", "value", "bs_year_label",
                    "detail_raw", "source", "verification_status"])
        for r in csv.DictReader(f):
            adj = (r.get("adjustments") or "").strip()
            if not adj:
                continue
            sym = r["symbol"].strip().upper()
            key = (sym, adj)
            if key in seen:
                continue
            seen.add(key)
            n_symbols += 1
            for clause in SPLIT_RE.split(adj):
                clause = clause.strip()
                if not clause:
                    continue
                at, val, yrs, raw = classify(clause)
                types[at] += 1
                n_actions += 1
                if at == "OTHER":
                    n_other += 1
                w.writerow([sym, at, val, yrs, raw, "zeuton",
                            "UNVERIFIED_SOURCE_ONLY"])
    result = {
        "generated_at": "2026-11-29",
        "source": str(SRC),
        "symbols_with_adjustments": n_symbols,
        "unique_action_clauses": n_actions,
        "unparsed_other": n_other,
        "type_counts": dict(types),
        "output": str(OUT_CSV),
        "note": ("bs_year_label is the raw '(YYYY/YYYY)' Nepali-FY label "
                 "from zeuton; no Gregorian conversion applied. zeuton-"
                 "derived only -> UNVERIFIED_SOURCE_ONLY."),
    }
    OUT_JSON.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2)[:1200])


if __name__ == "__main__":
    main()
