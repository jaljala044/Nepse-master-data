"""Consolidated per-key exception evidence consensus matrix.

Joins the OHLCV exception ledger with every preserved secondary-source
comparison artifact (ShareHub LTP batches/recoveries, Chukul OHLCV,
ShareSansar OHLCV, April 2026 floorsheet aggregates) into one row per
symbol/date key.

Consensus labels are evidence descriptors only — nothing here admits,
promotes, or mutates a ledger row.
"""
import csv, json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"
LEDGER = EVIDENCE / "ohlcv_exception_recovery_ledger_2026-11-28.csv"


def rows_of(pattern):
    out = []
    for p in sorted(EVIDENCE.glob(pattern)):
        with p.open(newline="", encoding="utf-8-sig") as f:
            out.extend(csv.DictReader(f))
    return out


def key(r):
    return (r["symbol"], r["date"])


def main():
    ledger = list(csv.DictReader(LEDGER.open(newline="", encoding="utf-8-sig")))

    def sh_match(r):
        if "ltp_matches_original_close" in r:
            return r.get("ltp_matches_original_close")
        if "close_matches_original" in r:
            return r.get("close_matches_original")
        if "provider_ltp" in r and "original_close" in r:
            try:
                return str(float(r["provider_ltp"]) == float(r["original_close"])).lower()
            except (TypeError, ValueError):
                return ""
        return ""

    sharehub = {}
    for r in (rows_of("sharehub_ltp_exception_comparison_batch*.csv")
              + rows_of("sharehub_ltp_missing_key_recovery_batch*.csv")
              + rows_of("recent_exception_ltp_comparison_*.csv")):
        sharehub[key(r)] = r

    chukul = {key(r): r for r in rows_of("chukul_ohlcv_exception_comparison_*.csv")}
    sansar = {key(r): r for r in rows_of("sharesansar_ohlcv_exception_comparison_*.csv")}
    floorsheet = {key(r): r for r in rows_of("april2026_floorsheet_ohlcv_comparison_*.csv")}

    def consensus(k):
        tags = []
        s = sharehub.get(k)
        if s:
            m = sh_match(s)
            tags.append("sharehub_ltp_match" if m == "true" else "sharehub_ltp_diff")
        c = chukul.get(k)
        if c and c.get("status") == "HOLD_FIELD_EVIDENCE_ONLY":
            tags.append("chukul_full_ohlc" if c["all_ohlc_match"] == "true"
                        else "chukul_hlc_only" if all(c[x] == "true" for x in
                        ("high_match", "low_match", "close_match")) else "chukul_partial")
        elif c:
            tags.append("chukul_no_bar")
        if k in sansar:
            tags.append("sharesansar_full_ohlc")
        if k in floorsheet:
            tags.append("floorsheet_contract_ohlc")
        if not tags:
            return "NO_SECONDARY_EVIDENCE"
        return "|".join(tags)

    out_rows = []
    for r in ledger:
        k = key(r)
        out_rows.append({
            "symbol": k[0], "date": k[1],
            "ledger_open": r["open"], "ledger_high": r["high"],
            "ledger_low": r["low"], "ledger_close": r["close"],
            "sharehub_evidence": "yes" if k in sharehub else "no",
            "sharehub_ltp_matches_close": sh_match(sharehub[k]) if k in sharehub else "",
            "chukul_status": chukul[k].get("status", "") if k in chukul else "NO_CAPTURE",
            "chukul_all_ohlc_match": chukul[k].get("all_ohlc_match", "") if k in chukul else "",
            "sharesansar_all_ohlc_match": sansar[k].get("all_ohlc_match", "") if k in sansar else "",
            "floorsheet_evidence": "yes" if k in floorsheet else "",
            "consensus": consensus(k),
            "status": "HOLD_FIELD_EVIDENCE_ONLY",
        })

    out = EVIDENCE / "exception_evidence_consensus_matrix_2026-11-29.csv"
    with out.open("w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        wr.writeheader()
        wr.writerows(out_rows)

    counts = {}
    for r in out_rows:
        counts[r["consensus"]] = counts.get(r["consensus"], 0) + 1
    summary = {"total_keys": len(out_rows), "consensus_counts": counts,
               "note": "Evidence descriptors only; no admission or promotion."}
    (EVIDENCE / "exception_evidence_consensus_summary_2026-11-29.json").write_text(
        json.dumps(summary, indent=2) + "\n")
    for k, v in sorted(counts.items(), key=lambda x: -x[1]):
        print(f"{v:5d}  {k}")


if __name__ == "__main__":
    main()
