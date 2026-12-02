"""Agent-6: market & sector data readiness audit + versioned handoff.

Validates existing market/sector artifacts (no rebuild), computes market-wide
daily turnover from dedup'd floorsheet contract tape, emits an effective-date-
flagged sector map for Agent 5, and produces one versioned handoff package
for Agent 2. Research-only: admitted_records=0.

Inputs (all local, already staged/committed):
  verified/sector/sector_history.csv      hf_indices lineage, 1997->2026-08
  verified/sector/sector_data_daily.csv   YONEPSE+SocrateAI, 2026 only
  verified/market_sentiment/market_breadth_daily.csv
  verified/market_sentiment/market_summary_daily.csv  2026 only
  verified/sector/sector_rotation_{weekly,monthly}.csv
  data/staging/kaggle_floorsheet/NEPSE_data/<year>/<date>_floorsheet.csv
  data/staging/menace_full/data/sector.json           point-in-time snapshot
  evidence/security_identity_lifecycle_master_*.csv   Agent-3 lifecycle evidence

Outputs:
  evidence/agent6_market_turnover_daily_2015_2026.csv
  evidence/agent6_sector_symbol_map_snapshot_2026-12-01.csv
  evidence/agent6_market_sector_readiness_2026-12-01.json
  evidence/agent6_market_sector_handoff_v1.json
"""
import csv, json, hashlib
import pandas as pd
from decimal import Decimal
from pathlib import Path
from collections import defaultdict, Counter

ROOT = Path(__file__).resolve().parents[1]
ARC = Path(__import__("os").environ.get(
    "NEPSE_MASTER_DATA_ROOT", Path(__file__).resolve().parents[1]))
STG = ARC / "data/staging"
EV = ROOT / "evidence"
VER = ROOT / "verified"
STAMP = "2026-12-01"
D0 = Decimal("0")
FULL_TAPE_START = "2021-01-01"  # pre-2021 kaggle files are thin/partial tape


def num(x):
    try:
        if x is None or str(x).strip() == "":
            return None
        return Decimal(str(x).replace(",", "").strip())
    except Exception:
        return None


def canon(v):
    if v is None:
        return None
    d = v if isinstance(v, Decimal) else Decimal(str(v))
    d = d.normalize()
    return int(d) if d == d.to_integral_value() else format(d.normalize(), "f")


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def floorsheet_dates():
    out = []
    base = STG / "kaggle_floorsheet/NEPSE_data"
    for ydir in sorted(base.iterdir()):
        if not ydir.is_dir():
            continue
        for f in sorted(ydir.glob("*_floorsheet.csv")):
            d = f.name.replace("_floorsheet.csv", "").replace("_", "-")
            out.append((d, f))
    return out


def market_turnover():
    """Per-date market turnover = sum over symbols of dedup sum(Amount).

    Dedup rule validated in agent6 recovery: published turnover == unique-
    Transact.No sum(Amount) (98.7% calibration). coverage_class marks the
    pre-2021 thin-tape era as a lower bound, not a complete total.
    """
    rows = []
    for d, p in floorsheet_dates():
        # Exact ingestion: contract id kept as STRING, quantity integer,
        # Amount converted to integer paisa (exact, no float). Rows with
        # non-integer quantity or >2-decimal amount are quarantined, not
        # coerced. Conflicting duplicate contracts (same symbol+Transact.No
        # with differing qty/amount) are rejected entirely and counted.
        df = pd.read_csv(
            p, usecols=["Symbol", "Transact. No.", "Quantity", "Amount"],
            dtype=str, keep_default_na=False, low_memory=False)
        n_rows = len(df)
        df = df[(df["Symbol"] != "") & (df["Transact. No."].str.strip() != "")
                & (df["Amount"].str.strip() != "")
                & (df["Quantity"].str.strip() != "")].copy()
        n_empty_dropped = n_rows - len(df)

        amt = df["Amount"].str.strip()
        parts = amt.str.split(".", expand=True)
        whole = parts[0]
        frac = parts[1] if parts.shape[1] > 1 else pd.Series(
            [""] * len(df), index=df.index)
        frac3 = parts[2] if parts.shape[1] > 2 else pd.Series(
            [""] * len(df), index=df.index)
        bad_amt = (~whole.str.fullmatch(r"\d+")
                   | frac.str.len().gt(2) | (frac3 != ""))
        qty = df["Quantity"].str.strip()
        bad_qty = ~qty.str.fullmatch(r"\d+(\.0+)?")
        ok = ~(bad_amt | bad_qty)
        quarantined = int((~ok).sum()) + n_empty_dropped
        df = df[ok].copy()
        # paisa = whole*100 + frac padded-right to 2
        frac2 = (frac[ok].fillna("") + "00").str[:2]
        df["_paisa"] = (whole[ok].astype("int64") * 100
                        + frac2.astype("int64"))
        # integer quantity
        df["_qty"] = (qty[ok].str.split(".").str[0]
                      .astype("int64"))
        df["_tid"] = df["Symbol"].str.strip() + "|" + \
            df["Transact. No."].str.strip()

        # conflicting duplicates: same _tid with >1 distinct (qty,paisa)
        nun = df.groupby("_tid", sort=False).agg(
            qn=("_qty", "nunique"), an=("_paisa", "nunique"))
        conflict_tids = set(nun[(nun["qn"] > 1) | (nun["an"] > 1)].index)
        n_conflict_contracts = len(conflict_tids)
        n_rows_in_conflicts = int(df["_tid"].isin(conflict_tids).sum())
        df = df[~df["_tid"].isin(conflict_tids)]
        n_before_dedup = len(df)
        df = df.drop_duplicates(subset="_tid", keep="first")
        n_identical_dups = n_before_dedup - len(df)

        g = df.groupby(df["Symbol"].str.strip(), observed=True)
        total_paisa = int(g["_paisa"].sum().sum())
        total_qty = int(g["_qty"].sum().sum())
        unique_contracts = len(df)
        rows.append({
            "trade_date": d,
            "market_turnover_dedup_npr": canon(
                Decimal(total_paisa) / Decimal(100)),
            "market_volume_dedup": canon(Decimal(total_qty)),
            "symbols_with_contracts": int(g.ngroups),
            "raw_contract_rows": n_rows,
            "unique_contracts": unique_contracts,
            "duplicate_rows_identical": n_identical_dups,
            "conflicting_contract_rows_rejected": n_rows_in_conflicts,
            "conflicting_contracts_rejected": n_conflict_contracts,
            "quarantined_malformed_rows": quarantined,
            "coverage_class": "PENDING",
            "source": "kaggle_floorsheet/NEPSE_data",
            "source_file": str(p),
            "source_file_sha256": sha256_file(p),
            "scope": "FLOORSHEET_EQUITY_UNIVERSE_NOT_TOTAL_MARKET",
            "derivation": "sum(Amount) over unique Transact.No per symbol "
                          "(exact paisa arithmetic; conflicting duplicates "
                          "rejected)",
        })
    # era medians for completeness flagging: pre-2021 files are thin-tape
    # era-wide; post-2021 files should carry ~full equity universe, so flag
    # individual files whose symbol count falls below 80% of era median.
    import statistics
    post = [r["symbols_with_contracts"] for r in rows
            if r["trade_date"] >= FULL_TAPE_START]
    pre = [r["symbols_with_contracts"] for r in rows
           if r["trade_date"] < FULL_TAPE_START]
    med_post = statistics.median(post) if post else 0
    med_pre = statistics.median(pre) if pre else 0
    for r in rows:
        if r["trade_date"] < FULL_TAPE_START:
            r["coverage_class"] = "FLOORSHEET_SCOPE_PARTIAL_ERA_PRE2021"
        elif med_post and r["symbols_with_contracts"] >= 0.8 * med_post:
            r["coverage_class"] = "FLOORSHEET_SCOPE_FILE_NOMINAL"
        else:
            r["coverage_class"] = "FLOORSHEET_SCOPE_FILE_PARTIAL"
        r["era_median_symbols"] = int(med_post if r["trade_date"] >=
                                    FULL_TAPE_START else med_pre)
    return rows


def audit_artifact(name, path, date_col, extra_checks=None):
    """Coverage/defect audit for one verified artifact."""
    res = {"artifact": name, "path": str(path.relative_to(ROOT)),
           "exists": path.exists()}
    if not path.exists():
        res["status"] = "MISSING"
        return res
    rows = list(csv.DictReader(open(path)))
    res["rows"] = len(rows)
    dates = sorted({r[date_col] for r in rows if r.get(date_col)})
    res["date_min"], res["date_max"] = (dates[0], dates[-1]) if dates else (None, None)
    res["unique_dates"] = len(dates)
    if "sector" in (rows[0].keys() if rows else []):
        sectors = Counter(r["sector"] for r in rows)
        res["sectors"] = len(sectors)
        res["rows_per_sector_min"] = min(sectors.values())
        res["rows_per_sector_max"] = max(sectors.values())
    if extra_checks:
        res.update(extra_checks(rows))
    res["status"] = "PRESENT"
    return res


def sector_map():
    """Point-in-time sector->symbol snapshot; NOT effective-dated."""
    p = STG / "menace_full/data/sector.json"
    sectors = json.loads(p.read_text())
    # lifecycle-verified symbols (Agent-3 evidence)
    verified_syms = set()
    p217 = EV / "p217_security_identity_master.csv"
    if p217.exists():
        for r in csv.DictReader(open(p217)):
            if r.get("lifecycle_evidence_status", "").startswith("verified"):
                verified_syms.add(r.get("symbol", ""))
    rows = []
    for sec in sectors:
        sname = sec.get("sector") or sec.get("name") or sec.get("id")
        for st in sec.get("stocks", []):
            sym = st.get("symbol")
            rows.append({
                "sector": sname, "symbol": sym,
                "can_trade_snapshot": st.get("can_trade"),
                "lifecycle_verified": sym in verified_syms,
                "effective_dating": "NONE_POINT_IN_TIME_SNAPSHOT",
                "snapshot_source": "menace_full/data/sector.json",
                "snapshot_source_sha256": sha256_file(p),
                "warning": "present-day classification only — MUST NOT be "
                           "used retrospectively without effective-dated "
                           "evidence (Agent-3 identity/lifecycle gate)"})
    return rows


def main():
    audits = []
    audits.append(audit_artifact(
        "sector_history", VER / "sector/sector_history.csv", "date"))
    audits.append(audit_artifact(
        "sector_data_daily", VER / "sector/sector_data_daily.csv", "date"))
    audits.append(audit_artifact(
        "market_breadth_daily", VER / "market_sentiment/market_breadth_daily.csv",
        "trade_date"))
    audits.append(audit_artifact(
        "market_summary_daily", VER / "market_sentiment/market_summary_daily.csv",
        "date"))
    audits.append(audit_artifact(
        "sector_rotation_weekly", VER / "sector/sector_rotation_weekly.csv",
        "period"))
    audits.append(audit_artifact(
        "sector_rotation_monthly", VER / "sector/sector_rotation_monthly.csv",
        "period"))

    # breadth coverage vs dates present
    breadth = list(csv.DictReader(open(
        VER / "market_sentiment/market_breadth_daily.csv")))
    breadth_missing_adv = sum(1 for r in breadth
                              if not r.get("advancing"))

    # market turnover computation
    to_rows = market_turnover()
    out_to = EV / "agent6_market_turnover_daily_2015_2026.csv"
    with open(out_to, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(to_rows[0].keys()))
        w.writeheader()
        for r in to_rows:
            w.writerow(r)

    # cross-check vs published market_summary_daily (2026 overlap)
    summary = {}
    sp = VER / "market_sentiment/market_summary_daily.csv"
    if sp.exists():
        for r in csv.DictReader(open(sp)):
            summary[r["date"]] = num(r.get("turnover_npr"))
    xcheck = []
    for r in to_rows:
        pub = summary.get(r["trade_date"])
        mine = num(r["market_turnover_dedup_npr"])
        if pub is not None and mine is not None:
            rel = abs(mine - pub) / max(abs(pub), Decimal("1"))
            xcheck.append({"date": r["trade_date"],
                           "floorsheet_dedup": canon(mine),
                           "published_summary": canon(pub),
                           "rel_diff": str(rel.quantize(Decimal("0.0001")))})

    # sector map
    smap = sector_map()
    out_map = EV / f"agent6_sector_symbol_map_snapshot_{STAMP}.csv"
    with open(out_map, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(smap[0].keys()))
        w.writeheader()
        for r in smap:
            w.writerow(r)

    readiness = {
        "artifact": "agent6_market_sector_readiness",
        "generated": STAMP,
        "artifact_audits": audits,
        "breadth_missing_advancing_count": breadth_missing_adv,
        "market_turnover": {
            "rows": len(to_rows),
            "date_min": to_rows[0]["trade_date"],
            "date_max": to_rows[-1]["trade_date"],
            "nominal_rows": sum(1 for r in to_rows
                                if r["coverage_class"]
                                == "FLOORSHEET_SCOPE_FILE_NOMINAL"),
            "partial_era_rows": sum(1 for r in to_rows
                                    if r["coverage_class"]
                                    == "FLOORSHEET_SCOPE_PARTIAL_ERA_PRE2021"),
            "partial_file_rows": sum(
                1 for r in to_rows if r["coverage_class"]
                == "FLOORSHEET_SCOPE_FILE_PARTIAL"),
            "published_crosscheck_rows": len(xcheck),
            "crosscheck_max_rel_diff": max(
                (abs(num(x["floorsheet_dedup"]) - num(x["published_summary"]))
                 / max(num(x["published_summary"]), Decimal("1"))
                 for x in xcheck), default=None),
            "caveat": "SCOPE = floorsheet equity universe only — systematically "
                      "below published total-market turnover (non-floor "
                      "instruments excluded; median ~5% under, worse on "
                      "PARTIAL_FILE rows). pre-2021 rows are LOWER BOUNDS "
                      "(thin/partial tape). dedup turnover == published "
                      "per-symbol turnover convention (98.7% calibration)",
        },
        "sector_map": {
            "rows": len(smap),
            "lifecycle_verified_rows": sum(1 for r in smap
                                           if r["lifecycle_verified"]),
            "effective_dating": "NONE — point-in-time snapshot; retrospective "
                                "use requires Agent-3 effective-dated evidence",
        },
        "known_gaps": [
            "market_summary_daily covers 2026 only — earlier market turnover "
            "now supplied by floorsheet-dedup series (lower-bound pre-2021)",
            "sector_data_daily covers 2026 only (YONEPSE+SocrateAI)",
            "no effective-dated sector membership history exists in any "
            "local source — sector.json is a present-day snapshot",
            "official NEPSE index history endpoints return 401/empty pre-"
            "2025-11 (established earlier)",
        ],
        "admitted_records": 0,
        "production_activation": False,
    }
    (EV / f"agent6_market_sector_readiness_{STAMP}.json").write_text(
        json.dumps(readiness, indent=1, default=str))

    handoff = {
        "artifact": "agent6_market_sector_handoff",
        "version": "agent6_market_sector_handoff_v1",
        "generated": STAMP,
        "baseline_commit": "c75d515339f9067f62056675248434d742fb9c8c",
        "for_agent2": {
            "sector_history": "verified/sector/sector_history.csv "
                              "(hf_indices lineage, 1997->2026-08, audited)",
            "sector_rotation": "verified/sector/sector_rotation_{weekly,"
                               "monthly}.csv — point-in-time, no look-ahead "
                               "(period-keyed)",
            "market_breadth": "verified/market_sentiment/"
                              "market_breadth_daily.csv (2015->2026-11)",
            "market_turnover": out_to.name + " — NEW: floorsheet-scoped "
                              "daily turnover 2015->2026-04 (equity floorsheet "
                              "universe; UNDERCOUNTS published total-market "
                              "turnover ~5% median — non-floor instruments "
                              "excluded; pre-2021 lower-bound + 146 "
                              "PARTIAL_FILE rows flagged)",
            "market_summary": "verified/market_sentiment/"
                              "market_summary_daily.csv (2026 published "
                              "summaries only)",
        },
        "for_agent5": {
            "sector_symbol_map": out_map.name + " — point-in-time snapshot "
                                 "with lifecycle_verified flag; NOT "
                                 "effective-dated; do not use "
                                 "retrospectively without Agent-3 evidence",
        },
        "eligibility_restrictions": [
            "market_turnover floorsheet scope excludes non-floor instruments "
            "(bonds/mutual funds/odd-lot desks) — NOT a total-market figure; "
            "use market_summary_daily for published totals (2026 only)",
            "sector_history hf_indices lineage = NEPSE-published sub-index "
            "values republished; treat as secondary until official index "
            "feed auth obtained",
            "market_turnover pre-2021 = lower bound only",
            "breadth advance_pct denominator = symbols with both-day closes; "
            "coverage varies by era (early years <10 symbols/day)",
            "sector rotation returns are price-index returns — no dividend/"
            "CA adjustment applied (raw basis, consistent with dataset)",
        ],
        "admitted_records": 0,
        "production_activation": False,
    }
    (EV / "agent6_market_sector_handoff_v1.json").write_text(
        json.dumps(handoff, indent=1))

    print("turnover rows:", len(to_rows), to_rows[0]["trade_date"],
          "->", to_rows[-1]["trade_date"])
    print("sector map rows:", len(smap),
          "verified:", sum(1 for r in smap if r["lifecycle_verified"]))
    print("breadth missing advancing:", breadth_missing_adv)
    for a in audits:
        print(" ", a["artifact"], a.get("status"), a.get("rows"),
              a.get("date_min"), "->", a.get("date_max"))
    print("wrote", out_to.name, out_map.name,
          f"agent6_market_sector_readiness_{STAMP}.json",
          "agent6_market_sector_handoff_v1.json")


if __name__ == "__main__":
    main()
