"""Corroborate calendar gap/upgrade dates against pinned Chukul historydata.

Scans all 281 SHA-verified Chukul payloads (data/staging/chukul_historydata/,
pinned upstream commit) and counts symbols with a daily bar on each
adjudication date. Chukul bar timestamps are NPT-midnight epochs; dates are
normalized with +05:45. Emits review-only evidence — multi-symbol bar
presence corroborates that the market session occurred, but promotion of a
calendar row still requires upstream adjudication. admitted=0.
"""
import argparse
import csv
import datetime
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

CHUKUL_DIR = "data/staging/chukul_historydata"
SUMS = "evidence/pr469_baseline/chukul_historydata_2026-11-29_SHA256SUMS"
GAPS = "evidence/calendar_gap_adjudication_2026-11-29.csv"
UPGRADES = "evidence/project_accepted_upgrade_triage_2026-11-29.csv"
NPT = datetime.timedelta(hours=5, minutes=45)


def payload_dates(path):
    """Return (set of NPT dates, dict date->positive_volume_count)."""
    d = json.loads(path.read_text())
    t, vol = d.get("t", []), d.get("vol", [])
    dates = set()
    pos = Counter()
    for ts, v in zip(t, vol):
        day = (datetime.datetime.fromtimestamp(ts, datetime.UTC)
               + NPT).date().isoformat()
        dates.add(day)
        try:
            if float(v or 0) > 0:
                pos[day] += 1
        except (TypeError, ValueError):
            pass
    return dates, pos


def run(root, stamp):
    root = Path(root)
    # verify payload hashes before trusting contents
    sums = {}
    for line in (root / SUMS).read_text().splitlines():
        h, p = line.split()
        sums[p.split("/")[-1][:-5]] = h
    chukul_dir = root / CHUKUL_DIR
    payloads = {}
    bad = []
    for sym, h in sums.items():
        p = chukul_dir / f"{sym}.json"
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != h:
            bad.append(sym)
            continue
        payloads[sym] = p
    if bad:
        raise SystemExit(f"chukul payload hash mismatch/missing: {bad}")

    # market-day evidence: date -> (symbols_with_bar, symbols_pos_volume)
    market = Counter()
    posvol = Counter()
    for sym, p in payloads.items():
        dates, pos = payload_dates(p)
        for day in dates:
            market[day] += 1
        for day, n in pos.items():
            posvol[day] += n

    targets = []
    with (root / GAPS).open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            targets.append({"date": r["date"], "kind": "gap",
                            "prior": r["preliminary_classification"]})
    with (root / UPGRADES).open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            targets.append({"date": r["date"], "kind": "upgrade",
                            "prior": r["evidence_bucket"]})

    out = []
    classes = Counter()
    for t in targets:
        day = t["date"]
        n_bar = market.get(day, 0)
        n_pos = posvol.get(day, 0)
        if n_bar >= 20:
            cls = "CHUKUL_MULTI_SYMBOL_BAR_CORROBORATED"
        elif n_bar >= 3:
            cls = "CHUKUL_FEW_SYMBOL_BAR_REVIEW"
        elif n_bar > 0:
            cls = "CHUKUL_SINGLE_SYMBOL_ONLY_REVIEW"
        else:
            cls = "NO_CHUKUL_BAR_EVIDENCE"
        t.update({"chukul_symbols_with_bar": n_bar,
                  "chukul_symbols_positive_volume": n_pos,
                  "corroboration_class": cls})
        classes[cls] += 1
        out.append(t)

    csv_path = root / f"evidence/gap_upgrade_chukul_corroboration_{stamp}.csv"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["date", "kind", "prior",
                                      "chukul_symbols_with_bar",
                                      "chukul_symbols_positive_volume",
                                      "corroboration_class"])
    w.writeheader()
    w.writerows(out)
    csv_path.write_bytes(buf.getvalue().encode())

    summary = {
        "kind": "gap_upgrade_chukul_corroboration",
        "stamp": stamp,
        "payloads_verified": len(payloads),
        "targets": len(out),
        "classes": dict(classes),
        "by_kind": {k: dict(Counter(r["corroboration_class"] for r in out if r["kind"] == k))
                    for k in ("gap", "upgrade")},
        "admitted_records": 0,
        "canonical_promotion_allowed": False,
        "note": "Chukul multi-symbol bar presence corroborates a market session occurred on the date. It does not prove exchange session status or per-security trading for admission; upstream calendar adjudication required.",
    }
    json_path = root / f"evidence/gap_upgrade_chukul_corroboration_{stamp}.json"
    json_path.write_text(json.dumps(summary, indent=2) + "\n")
    return {"csv": str(csv_path.relative_to(root)),
            "json": str(json_path.relative_to(root)),
            "classes": dict(classes), "by_kind": summary["by_kind"]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
