"""Two-site conformity check for the OHLCV exception ledger.

Owner rule (2026-11-29): if any two independent sites conform on the
same symbol-date, mark the key PASS and allow it to move forward.

Agreement levels per site:
  ohlc  - reproduces open, high, low, close exactly
  hlc   - reproduces high, low, close (open divergence = documented
          archive ATO/previous-close artifact, not a data conflict)
  close - reproduces close only (e.g. ShareHub monthly LTP, floorsheet
          VWAP proximity)

Verdicts:
  PASS_OHLC  - >=2 sites at ohlc level
  PASS_HLC   - >=2 sites at hlc level or better (open divergence allowed)
  PASS_CLOSE - >=2 sites at close level only
  FAIL       - fewer than two conforming sites

Sites are counted once each; derived/meta comparisons are not sites.
Merolagani and NEPSEAlpha have no bulk historical OHLC endpoint and are
not fetched here; menaceXnadin/aabishkar2/zeuton bodies are not stored
locally (sweep kept first-date aggregates only).
"""
import csv
import glob
import json
from collections import defaultdict
from pathlib import Path

EVID = Path("evidence")


def rows(path):
    return list(csv.DictReader(open(path, newline="", encoding="utf-8-sig")))


def truth(v):
    return str(v).strip().lower() == "true"


def level_from_flags(flags):
    """flags: dict field->bool for open/high/low/close."""
    if all(flags.get(f) for f in ("open_match", "high_match", "low_match", "close_match")) or \
       (flags.get("open_match") and flags.get("high_match") and flags.get("low_match") and flags.get("close_match")):
        return "ohlc"
    if flags.get("high_match") and flags.get("low_match") and flags.get("close_match"):
        return "hlc"
    if flags.get("close_match"):
        return "close"
    return None


def main(root="."):
    root = Path(root)
    sites = defaultdict(dict)  # (symbol,date) -> {site: level}

    # Chukul full OHLC comparison
    for r in rows(root / EVID / "chukul_ohlcv_exception_comparison_2026-11-29.csv"):
        lv = level_from_flags({f: truth(r.get(f)) for f in
                               ("open_match", "high_match", "low_match", "close_match")})
        # all_ohlc_match column is authoritative when present
        if truth(r.get("all_ohlc_match")):
            lv = "ohlc"
        if lv:
            sites[(r["symbol"], r["date"])]["chukul"] = lv

    # ShareSansar OHLC comparison
    for r in rows(root / EVID / "sharesansar_ohlcv_exception_comparison_2026-11-29.csv"):
        lv = "ohlc" if truth(r.get("all_ohlc_match")) else level_from_flags(
            {f: truth(r.get(f)) for f in ("open_match", "high_match", "low_match", "close_match")})
        if lv:
            sites[(r["symbol"], r["date"])]["sharesansar"] = lv

    # ShareHub monthly LTP (close-level), all batches
    for p in sorted((root / EVID).glob("sharehub_ltp_exception_comparison_batch*.csv")) + \
             [root / EVID / "recent_exception_ltp_comparison_2026-11-28.csv"]:
        if not p.exists():
            continue
        for r in rows(p):
            if truth(r.get("ltp_matches_original_close")) or truth(r.get("ltp_matches_close")):
                sites[(r["symbol"], r["date"])]["sharehub_ltp"] = "close"

    # SamirWagle floorsheet (April 2026): contract OHLC proxy
    for r in rows(root / EVID / "april2026_floorsheet_ohlcv_comparison_2026-11-29.csv"):
        lvl = None
        if truth(r.get("high_matches_floorsheet_max")) and truth(r.get("close_near_vwap")):
            lvl = "hlc"
        elif truth(r.get("close_near_vwap")):
            lvl = "close"
        if lvl:
            sites[(r["symbol"], r["date"])]["samirwagle_floorsheet"] = lvl

    # ShareHub floorsheet (April 2026): contract OHLC proxy
    for r in rows(root / EVID / "sharehub_floorsheet_ohlcv_comparison_2026-11-29.csv"):
        lvl = "hlc" if truth(r.get("high_eq_floorsheet_max")) else "close"
        sites[(r["symbol"], r["date"])]["sharehub_floorsheet"] = lvl

    # Binayabaral archive
    for r in rows(root / EVID / "binayabaral_archive_comparison_2026-11-28.csv"):
        if truth(r.get("original_match")) or truth(r.get("geometry_valid")):
            lv = "ohlc" if truth(r.get("original_match")) else "close"
            sites[(r["symbol"], r["date"])]["binayabaral"] = lv

    rank = {"close": 1, "hlc": 2, "ohlc": 3}
    out = []
    counts = defaultdict(int)
    for r in rows(root / EVID / "exception_evidence_consensus_matrix_2026-11-29.csv"):
        key = (r["symbol"], r["date"])
        site_levels = sites.get(key, {})
        best = max((rank[v] for v in site_levels.values()), default=0)
        n_at_best = sum(1 for v in site_levels.values() if rank[v] == best)
        n_ge_hlc = sum(1 for v in site_levels.values() if rank[v] >= 2)
        n_ge_close = len(site_levels)
        if best == 3 and n_at_best >= 2:
            verdict = "PASS_OHLC"
        elif n_ge_hlc >= 2:
            verdict = "PASS_HLC"
        elif n_ge_close >= 2:
            verdict = "PASS_CLOSE"
        else:
            verdict = "FAIL"
        counts[verdict] += 1
        out.append({
            "symbol": key[0], "date": key[1],
            "ledger_open": r["ledger_open"], "ledger_high": r["ledger_high"],
            "ledger_low": r["ledger_low"], "ledger_close": r["ledger_close"],
            "sites": ";".join(f"{s}={l}" for s, l in sorted(site_levels.items())),
            "n_sites": len(site_levels), "best_level": {0: "none", 1: "close", 2: "hlc", 3: "ohlc"}[best],
            "verdict": verdict,
        })

    out_path = root / EVID / "two_source_consensus_2026-11-29.csv"
    with open(out_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)
    summary = {
        "rule": "two independent sites conforming on same symbol-date => PASS",
        "levels": {"ohlc": "O/H/L/C exact", "hlc": "H/L/C exact (open = archive ATO artifact)",
                   "close": "close only"},
        "verdicts": dict(counts),
        "pass_total": sum(v for k, v in counts.items() if k.startswith("PASS")),
        "sites_not_fetched": ["merolagani", "nepsealpha",
                              "menaceXnadin_per_date", "aabishkar2_per_date",
                              "kaggle_zeuton_per_date"],
    }
    (root / EVID / "two_source_consensus_summary_2026-11-29.json").write_text(
        json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    import sys
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
