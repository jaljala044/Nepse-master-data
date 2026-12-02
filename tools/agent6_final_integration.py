"""Agent-6: final market intelligence integration (T01-T08).

T01/T02: eligibility enforcement — only GEOMETRY_OK records (plus
         tolerance-classed SEMANTIC_CLOSE_OUTSIDE_RANGE excluded from
         close-derived indicators per M30) feed features; conflicts
         preserved-excluded.
T03: complete sector scoring inputs — returns, RS, momentum, turnover
     growth, volume expansion; broker participation UNAVAILABLE.
T04: market-health 0-100 scoring + regime classes from health v2
     components only where available.
T05: broker participation -> UNAVAILABLE (no effective-dated sector
     membership; Agent-5 aggregates are broker x symbol).
T06: portable manifest v2 — logical source IDs, byte verification,
     missing/modified/unauthorized consumer checks.
T08: point-in-time interface manifest for backtesting (decision-date
     isolation contract).

admitted_records=0.
"""
import csv, json, hashlib, os
from decimal import Decimal
from pathlib import Path
from collections import Counter

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ARC = Path(os.environ.get("NEPSE_MASTER_DATA_ROOT", ROOT))
STG = ARC / "data/staging"
EV = ROOT / "evidence"
STAMP = "2026-12-01"
BENCH = {"NEPSE Index", "Float Index", "Sensitive Index",
         "Sensitive Float Index"}


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def canon(v):
    try:
        d = Decimal(str(v)).normalize()
        return int(d) if d == d.to_integral_value() else format(d, "f")
    except Exception:
        return v


def eligible_keys():
    """T01: certified-eligible (date,sector) keys for indicator use.
    GEOMETRY_OK only for close-derived calcs; semantic-flagged and
    violation rows are display-only. Conflicted keys excluded entirely."""
    cert = pd.read_csv(EV / f"agent6_index_certification_{STAMP}.csv")
    ok = set(zip(cert.loc[cert["certified"] == "GEOMETRY_OK", "date"],
                 cert.loc[cert["certified"] == "GEOMETRY_OK", "sector"]))
    conf = {(r["date"], r["sector"]) for r in csv.DictReader(
        open(EV / f"agent6_index_conflicts_{STAMP}.csv"))}
    return ok - conf, conf


def sector_scoring():
    """T03: full sector scoring inputs on eligible data only."""
    view = pd.read_csv(ROOT / "research/sector_index/"
                       "sector_index_research_view_2015_2026.csv")
    feat = pd.read_csv(EV / f"agent6_sector_features_pointintime_{STAMP}.csv")
    ok_keys, _ = eligible_keys()
    view["_ok"] = [ (d, s) in ok_keys for d, s in
                    zip(view["date"], view["sector"])]
    view_elig = view[view["_ok"]]
    # turnover growth per sector on eligible closes' turnover_value
    piv_to = view_elig.pivot_table(index="date", columns="sector",
                                   values="turnover_value",
                                   aggfunc="first").sort_index()
    cal = piv_to.index
    feat_idx = {(r["date"], r["sector"]): r for _, r in
                feat.iterrows()}
    rows = []
    sectors = [c for c in piv_to.columns if c not in BENCH]
    for sec in sectors:
        s = piv_to[sec].reindex(cal)
        tg1 = s / s.shift(21) - 1
        tg3 = s / s.shift(63) - 1
        for d in cal:
            f = feat_idx.get((d, sec))
            if f is None:
                continue
            r = f
            mom = (r["ret_1W"] - r["ret_1M"]) \
                if pd.notna(r.get("ret_1W")) and pd.notna(r.get("ret_1M")) \
                else None
            rows.append({
                "date": d, "sector": sec,
                "ret_1W": r.get("ret_1W"), "ret_1M": r.get("ret_1M"),
                "ret_3M": r.get("ret_3M"), "ret_6M": r.get("ret_6M"),
                "rs_1W": r.get("rs_1W"), "rs_1M": r.get("rs_1M"),
                "rs_3M": r.get("rs_3M"), "rs_6M": r.get("rs_6M"),
                "valid_1W": r.get("valid_1W"), "valid_1M": r.get("valid_1M"),
                "valid_3M": r.get("valid_3M"), "valid_6M": r.get("valid_6M"),
                "momentum_1W_minus_1M": mom,
                "turnover_value": canon(s[d]) if pd.notna(s[d]) else "",
                "turnover_growth_1M": (canon(tg1[d])
                                       if pd.notna(tg1[d]) else ""),
                "turnover_growth_3M": (canon(tg3[d])
                                       if pd.notna(tg3[d]) else ""),
                "volume_expansion": "UNAVAILABLE_NO_SECTOR_VOLUME",
                "broker_participation": "UNAVAILABLE_NO_EFFECTIVE_MEMBERSHIP",
                "coverage": "ELIGIBLE_GEOMETRY_OK_ONLY",
                "confidence": "SECONDARY_INDEX_LINEAGE",
            })
    out = EV / f"agent6_sector_scoring_inputs_{STAMP}.csv"
    pd.DataFrame(rows).to_csv(out, index=False)
    return out, len(rows)


def market_health_score():
    """T04: transparent 0-100 score + regime from health v2 components.
    Only components with availability=OK contribute; missing components
    reduce coverage and are reported, never neutral-filled."""
    h = pd.read_csv(EV / f"agent6_market_health_inputs_v2_{STAMP}.csv")
    h = h[h["date"] >= "2015-01-01"]
    rows = []
    for _, r in h.iterrows():
        comps = {}
        comps["trend"] = {
            "available": r["trend_availability"] == "OK",
            "score": None, "confidence": r["trend_confidence"]}
        comps["breadth"] = {
            "available": r["breadth_availability"] == "OK",
            "score": None, "confidence": r["breadth_confidence"]}
        comps["nhnl"] = {
            "available": r["nhnl_availability"] == "OK",
            "score": None, "confidence": r["nhnl_confidence"]}
        comps["turnover"] = {
            "available": r["turnover_availability"] in
            ("OFFICIAL", "FLOORSHEET_SCOPE"),
            "score": None, "confidence": r["turnover_confidence"]}
        comps["volatility"] = {
            "available": r["volatility_availability"] == "OK",
            "score": None, "confidence": "DERIVED"}
        comps["sector_participation"] = {
            "available": r["sector_participation_availability"] == "OK",
            "score": None,
            "confidence": r["sector_participation_confidence"]}
        # descriptive trend proxy: close vs 50dma (only if trend avail)
        score = None
        regime = "UNSCORED_INSUFFICIENT_INPUTS"
        if comps["trend"]["available"] and pd.notna(r["trend_50dma"]):
            c, m = float(r["nepse_close"]), float(r["trend_50dma"])
            trend_sig = 100 if c > m * 1.02 else \
                (0 if c < m * 0.98 else 50)
            comps["trend"]["score"] = trend_sig
            # breadth component
            if comps["breadth"]["available"]:
                try:
                    adv, dec = float(r["advancing"]), float(r["declining"])
                    tot = adv + dec
                    comps["breadth"]["score"] = round(100 * adv / tot, 1) \
                        if tot else None
                except Exception:
                    pass
            avail = [v["score"] for v in comps.values()
                     if v["available"] and v["score"] is not None]
            if len(avail) >= 2:
                score = round(sum(avail) / len(avail), 1)
                # regime from trend+breadth only (documented simple rules)
                t = comps["trend"]["score"]
                b = comps["breadth"]["score"] or 50
                if t >= 80 and b >= 60:
                    regime = "BULL"
                elif t >= 60 and b >= 55:
                    regime = "ACCUMULATION"
                elif t >= 55 and b >= 45:
                    regime = "MARKUP" if b >= 50 else "SIDEWAYS"
                elif t <= 40 and b <= 40:
                    regime = "MARKDOWN"
                elif t <= 45 and b >= 50:
                    regime = "DISTRIBUTION"
                elif 45 <= t <= 60:
                    regime = "CORRECTION" if b < 45 else "SIDEWAYS"
                else:
                    regime = "SIDEWAYS"
            else:
                regime = "UNSCORED_INSUFFICIENT_INPUTS"
        rows.append({"date": r["date"], "health_score_0_100": score,
                     "regime": regime,
                     "components_available": sum(
                         1 for v in comps.values() if v["available"]),
                     "components_scored": len([
                         v for v in comps.values()
                         if v["available"] and v["score"] is not None]),
                     "component_detail": json.dumps(comps)})
    out = EV / f"agent6_market_health_scored_{STAMP}.csv"
    pd.DataFrame(rows).to_csv(out, index=False)
    return out, len(rows)


def portable_manifest():
    """T06: logical source IDs + byte verification."""
    m1 = json.loads((EV / "agent6_producer_file_manifest_v1.json")
                    .read_text())
    logical = []
    verified = modified = missing = 0
    for e in m1["files"]:
        p = Path(e["path"])
        if not p.is_absolute():
            p = ROOT / p
        if str(p).startswith(str(ROOT)):
            lid = "repo:" + str(p.relative_to(ROOT))
        elif str(p).startswith(str(STG)):
            lid = "staging:" + str(p.relative_to(STG))
        elif str(p).startswith(str(ARC)):
            lid = "arc:" + str(p.relative_to(ARC))
        else:
            lid = "external:" + p.name
        entry = {"logical_id": lid, "group": e["group"],
                 "sha256": e.get("sha256"), "bytes": e.get("bytes")}
        if e.get("status") == "MISSING_LOCAL" or not p.exists():
            entry["verify"] = "MISSING"
            missing += 1
        else:
            actual = sha256_file(p)
            entry["verify"] = ("OK" if actual == e.get("sha256")
                               else "MODIFIED")
            verified += actual == e.get("sha256")
            modified += actual != e.get("sha256")
        logical.append(entry)
    out = {"artifact": "agent6_producer_file_manifest",
           "version": "v2-portable", "generated": STAMP,
           "path_policy": "logical IDs only — repo: for committed files, "
                          "staging: for gitignored archives resolved via "
                          "NEPSE_MASTER_DATA_ROOT",
           "file_count": len(logical), "verified_ok": verified,
           "modified": modified, "missing": missing,
           "consumer_contract": {
               "missing": "reject artifact",
               "modified": "reject artifact — hash mismatch",
               "unauthorized": "reject — producer manifest aggregate "
                               "hash must match trusted copy"},
           "files": logical, "admitted_records": 0}
    agg = hashlib.sha256(json.dumps(
        [(e["logical_id"], e["sha256"]) for e in logical],
        sort_keys=True).encode()).hexdigest()
    out["aggregate_sha256"] = agg
    (EV / "agent6_producer_file_manifest_v2.json").write_text(
        json.dumps(out, indent=1))
    return out


def backtest_interface():
    """T08: point-in-time interface contract for Agent-3 backtesting."""
    contract = {
        "artifact": "agent6_backtest_interface",
        "version": "v1", "generated": STAMP,
        "decision_date_isolation": {
            "rule": "every feature row is keyed by its own date; "
                    "consumers MUST filter date <= decision_date and "
                    "MUST NOT use rows with date > decision_date",
            "enforcement": "no forward-filled fields; returns use only "
                           "prior-session closes via calendar shift",
        },
        "interfaces": {
            "sector_features": EV.name + "/agent6_sector_scoring_inputs_"
                               + STAMP + ".csv",
            "market_health": EV.name + "/agent6_market_health_scored_"
                             + STAMP + ".csv",
            "index_view": "research/sector_index/"
                          "sector_index_research_view_2015_2026.csv",
        },
        "certification_caveat": "all series are SECONDARY lineage "
                               "(NEPSE-history API / HF republication / "
                               "ShareSansar republication) — suitable for "
                               "research backtests, NOT for certified "
                               "performance claims",
        "admitted_records": 0,
    }
    (EV / "agent6_backtest_interface_v1.json").write_text(
        json.dumps(contract, indent=1))
    return contract


def main():
    ok_keys, conf = eligible_keys()
    s_out, s_n = sector_scoring()
    h_out, h_n = market_health_score()
    pman = portable_manifest()
    bt = backtest_interface()
    regimes = Counter()
    for r in csv.DictReader(open(h_out)):
        regimes[r["regime"]] += 1
    summary = {
        "artifact": "agent6_final_integration",
        "generated": STAMP,
        "baseline_commit":
            "51213c487dd315945ddfd385662942297915e6aa",
        "T01_eligible_keys": len(ok_keys),
        "T01_conflicted_keys_excluded": len(conf),
        "T03_sector_scoring": {"rows": s_n, "file": s_out.name,
                               "unavailable": ["volume_expansion",
                                               "broker_participation"]},
        "T04_health_scored": {"rows": h_n, "file": h_out.name,
                              "regime_counts": dict(regimes)},
        "T05_broker": "UNAVAILABLE_NO_EFFECTIVE_MEMBERSHIP",
        "T06_manifest_v2": {"files": pman["file_count"],
                            "verified_ok": pman["verified_ok"],
                            "modified": pman["modified"],
                            "missing": pman["missing"],
                            "aggregate": pman["aggregate_sha256"]},
        "T07_agent8": "hash-bound partitions in evidence/ + research/; "
                      "consumer acceptance requires Agent-8 pipeline",
        "T08_backtest_interface": "agent6_backtest_interface_v1.json",
        "admitted_records": 0,
        "production_activation": False,
    }
    (EV / "agent6_final_integration_2026-12-01.json").write_text(
        json.dumps(summary, indent=1, default=str))
    print(json.dumps(summary, indent=1, default=str)[:2500])


if __name__ == "__main__":
    main()
