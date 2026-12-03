"""P194 — floorsheet/OHLCV source lineage & independence audit.

Builds machine-readable lineage register with provenance evidence,
corrects P190 effective independent coverage, and emits tests data.
"""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"

# Provenance established from repo metadata, README/structure inspection,
# filename conventions and prior audits (P131 lineage JSON, AGENTS.md).
LINEAGE = {
    "kaggle_floorsheet": {
        "upstream": "MeroLagani Floorsheet.aspx scrape",
        "lineage_id": "merolagani_csv",
        "independent": False,
        "evidence": "NEPSE_data tree mirrors merolagani daily floorsheet "
                    "export; kaggle dataset 'nepse-historical-data'",
        "retrieval": "kaggle zip 2026-11",
        "confidence": "high",
    },
    "rajeevpaudel_floorsheet_raw": {
        "upstream": "MeroLagani Floorsheet.aspx scrape (GitHub mirror)",
        "lineage_id": "merolagani_csv",
        "independent": False,
        "evidence": "same YYYY/MM/DD floorsheet.csv layout + contract ids "
                    "as kaggle; GitHub repo rajeevpaudel",
        "retrieval": "github clone 2026-11",
        "confidence": "high",
    },
    "nepse_historical": {
        "upstream": "MeroLagani scrape (samir/secondary repack)",
        "lineage_id": "merolagani_csv",
        "independent": False,
        "evidence": "NEPSE_data subtree inside scraper repos",
        "retrieval": "github 2026-11",
        "confidence": "medium",
    },
    "hf_floorsheet": {
        "upstream": "urekmazino/hf NEPSE dataset (publisher unknown scrape)",
        "lineage_id": "urekmazino_hf",
        "independent": True,
        "independent_group": "floorsheet_csv_non_merolagani",
        "evidence": "distinct filename/field layout (Transact. No., "
                    "Buyer/Seller columns), parquet+csv",
        "retrieval": "huggingface 2026-11",
        "confidence": "medium",
    },
    "yonepse_floorsheet_tail": {
        "upstream": "yonepse/shubhamnpk floorsheet API scrape",
        "lineage_id": "yonepse_shubhamnpk",
        "independent": True,
        "independent_group": "floorsheet_csv_non_merolagani",
        "evidence": "JSON per-date captures from yonepse.in API",
        "retrieval": "github/API 2026-11",
        "confidence": "high",
    },
    "yonepse_floorsheet_gaps": {
        "upstream": "yonepse/shubhamnpk floorsheet API scrape",
        "lineage_id": "yonepse_shubhamnpk",
        "independent": True,
        "independent_group": "floorsheet_csv_non_merolagani",
        "evidence": "same scraper lineage as tail",
        "retrieval": "github/API 2026-11",
        "confidence": "high",
    },
    "mazinod13_floorsheet": {
        "upstream": "mazinod13 GitHub floorsheet export",
        "lineage_id": "mazinod13",
        "independent": True,
        "independent_group": "floorsheet_csv_non_merolagani",
        "evidence": "distinct repo export; needs field-level diff vs merolagani",
        "retrieval": "github 2026-11",
        "confidence": "medium",
    },
    "samir_repo_floorsheet": {
        "upstream": "SamirWagle/Nepse-All-Scraper (NEPSE API scrape)",
        "lineage_id": "samirwagle",
        "independent": True,
        "independent_group": "floorsheet_csv_non_merolagani",
        "evidence": "scraper pulls NEPSE floor-sheet API directly",
        "retrieval": "github 2026-11",
        "confidence": "high",
    },
    "samir_floorsheet_2026-04": {
        "upstream": "SamirWagle/Nepse-All-Scraper",
        "lineage_id": "samirwagle",
        "independent": True,
        "independent_group": "floorsheet_csv_non_merolagani",
        "retrieval": "github 2026-11",
        "confidence": "high",
    },
    "chukul_floorsheet": {
        "upstream": "chukul.com/api/data/floorsheet (independent site)",
        "lineage_id": "chukul_independent",
        "independent": True,
        "independent_group": "floorsheet_api_non_merolagani",
        "evidence": "proprietary JSON API, transaction-level buyer/seller",
        "retrieval": "live API harvest 2026-11/12",
        "confidence": "high",
    },
    "nepse_floorsheet_monthly": {
        "upstream": "SocrateAI parquet floorsheet (NEPSE-derived)",
        "lineage_id": "socrateai_parquet",
        "independent": "unknown",
        "evidence": "parquet conversion of NEPSE monthly floorsheet PDFs/data",
        "retrieval": "local zip 2026-11",
        "confidence": "low",
    },
    # OHLCV archives — AGENTS.md: all one lineage except chukul/sharehub
    "zeuton": {"upstream": "NEPSE history API via kaggle", "lineage_id":
               "nepse_history_api", "independent": False,
               "evidence": "byte-identical bars to sharesansar/srijan",
               "confidence": "high"},
    "chukul_historydata": {"upstream": "chukul.com history API",
                           "lineage_id": "chukul_independent",
                           "independent": True, "confidence": "high"},
    "sharehub_ltp": {"upstream": "sharehub.nepal LTP",
                     "lineage_id": "sharehub_independent",
                     "independent": True, "confidence": "medium"},
    "srijan_nepse_data": {"upstream": "ShareSansar-derived",
                          "lineage_id": "nepse_history_api",
                          "independent": False, "confidence": "high"},
    "menace_full": {"upstream": "menaceXnadin NEPSE scraper",
                    "lineage_id": "menace_unverified",
                    "independent": "unknown", "confidence": "low"},
}


def overlap_windows():
    """Date overlap between independent floorsheet groups, from coverage."""
    p = EV / "p190_chukul_cross_source_reconciliation_2026-12-01.json"
    out = {}
    if p.exists():
        d = json.loads(p.read_text())
        out["chukul_vs_kaggle_dates"] = (d.get("per_source_vs_chukul", {})
                                       .get("kaggle", {}).get("dates_compared"))
        out["chukul_vs_rajeevpaudel_dates"] = (
            d.get("per_source_vs_chukul", {}).get("rajeevpaudel", {})
            .get("dates_compared"))
    # chukul bydate staged range
    cdir = ROOT / "data/staging/chukul_floorsheet/bydate"
    if cdir.exists():
        dates = sorted(p.stem for p in cdir.glob("*.json"))
        out["chukul_bydate_staged"] = [dates[0] if dates else None,
                                       dates[-1] if dates else None,
                                       len(dates)]
    return out


def main():
    groups = defaultdict(list)
    for k, v in LINEAGE.items():
        groups[v["lineage_id"]].append(k)
    independent_groups = sorted({v["lineage_id"] for v in LINEAGE.values()
                                 if v.get("independent") is True})
    out = {
        "task": "P194", "generated": "2026-12-01",
        "lineage_register": LINEAGE,
        "lineage_groups": dict(groups),
        "independent_lineage_ids": independent_groups,
        "corrected_p190_note": (
            "P190 compared chukul vs kaggle/rajeevpaudel — but kaggle and "
            "rajeevpaudel are the SAME merolagani_csv lineage, so those are "
            "cross-format checks within one upstream, not independent "
            "corroboration. Genuinely independent floorsheet comparisons "
            "require chukul vs hf/yonepse/mazinod13/samir, which had no "
            "overlapping staged dates in the 2023+ window. Effective "
            "independent floorsheet corroboration = UNAVAILABLE for the "
            "overlap window; chukul tapes remain single-source evidence."),
        "overlap_windows": overlap_windows(),
        "admitted_records": 0,
    }
    (EV / "p194_source_lineage_register_2026-12-01.json").write_text(
        json.dumps(out, indent=1) + "\n")
    print(json.dumps({"groups": dict(groups),
                      "independent": independent_groups}, indent=1))


if __name__ == "__main__":
    main()
