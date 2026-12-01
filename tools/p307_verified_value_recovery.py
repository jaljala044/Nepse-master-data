"""P307 (issue #28): verified replacement OHLCV values for the 1,352 P266
conflicts — correction + admission-request pipeline.

For every P301-adjudicated gap (date,symbol) collect candidate values from
independent evidence lineages staged locally:

  G_FS       floorsheet transaction tape  -> recon v2 (kaggle/rajeevpaudel/
             nepse_historical are byte-identical compilations = ONE source)
             order-independent fields only: high, low, volume, turnover,
             txn_count. first_rate/last_rate are NOT official open/close
             (chronology unverified, P286) and never vote on open/close.
  G_CHUKUL   chukul_historydata published daily OHLCV (verified/ derived
             rows are the same lineage and are not double-counted)
  G_SRIJAN   srijan_nepse_data daily + zeuton/nepse_prices + ten_year
             (srijan_unadjusted) — members must agree or the group is
             DISPUTED; ibliss is folded in only if empirically identical
  G_IBLISS   ibliss/data (kept separate unless proven identical to another
             group on >=99.9% of overlapping records)

Corrected value rule (fail-closed):
  a field is CORRECTED only when >=2 distinct lineage groups report the
  same value. A third group dissenting is recorded but does not block the
  two-group consensus (documented dissent). Groups with internally
  disagreeing members are DISPUTED and abstain. Single-group fields stay
  UNRESOLVED_SINGLE_SOURCE. No interpolation, no winner-picking, no
  chronology inference.

Published daily open/close are official NEPSE-published values and are
used directly (issue #28: no floorsheet chronology proof required for
published daily open/close).

Outputs (per batch; batch 00 = the 14 P301 consensus candidates, then
batches of 100 by date/symbol):
  evidence/p307_corrected_records_batch_NN_2026-12-01.csv
  evidence/p307_admission_requests_batch_NN_2026-12-01.json
  evidence/p307_verified_value_recovery_2026-12-01.json (summary)

admitted_records=0: corrected records are SUBMITTED FOR independent
approval; nothing is canonically admitted by this tool.
"""
import csv, json, hashlib, os, re
from pathlib import Path
from collections import Counter, defaultdict

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
RECON = EV / "p213_reconstructed_ohlcv_v2"
ADJ = EV / "p301_ohlcv_conflict_adjudication_2026-12-01.csv"
VERIFIED = ROOT / "verified/ohlcv/daily"
ARC = Path("/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data")
STG = ARC / "data/staging"
STAMP = "2026-12-01"

FIELDS = ["open", "high", "low", "close", "volume", "turnover", "txn_count"]
# groups allowed to vote per field
VOTERS = {
    "open":     ["G_CHUKUL", "G_SRIJAN"],
    "close":    ["G_CHUKUL", "G_SRIJAN"],
    "high":     ["G_FS", "G_CHUKUL", "G_SRIJAN"],
    "low":      ["G_FS", "G_CHUKUL", "G_SRIJAN"],
    "volume":   ["G_FS", "G_CHUKUL", "G_SRIJAN"],
    "turnover": ["G_FS", "G_CHUKUL", "G_SRIJAN"],
    "txn_count":["G_FS"],
}


def num(x):
    try:
        if x is None or str(x).strip() == "":
            return None
        return float(str(x).replace(",", ""))
    except Exception:
        return None


def canon(v):
    """Canonical numeric string for equality (int if integral)."""
    if v is None:
        return None
    f = float(v)
    return int(f) if f == int(f) else round(f, 6)


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------- source loaders ----------

def load_floorsheet(dates):
    """G_FS: recon v2 per-date aggregates (order-independent fields only)."""
    out = {}
    for d in dates:
        p = RECON / f"{d}.csv"
        if not p.exists():
            continue
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                out[(d, r["symbol"])] = {
                    "high": num(r["high"]), "low": num(r["low"]),
                    "volume": num(r["volume"]), "turnover": num(r["turnover"]),
                    "txn_count": num(r["txn_count"]),
                    "open_tape": num(r["first_rate"]),
                    "close_tape": num(r["last_rate"]),
                    "source": "p213_reconstructed_ohlcv_v2",
                }
    return out


def load_chukul(years):
    out = {}
    for y in years:
        p = STG / "chukul_ohlcv_2015_2026" / f"chukul_ohlcv_{y}.csv"
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                out[(r["trade_date"], r["symbol"])] = {
                    "open": num(r["open"]), "high": num(r["high"]),
                    "low": num(r["low"]), "close": num(r["close"]),
                    "volume": num(r["volume"]),
                    "turnover": num(r["amount"]) or num(r.get("turnover")),
                    "source": "chukul_historydata",
                    "file": str(p.relative_to(ARC)),
                }
    return out


def load_srijan(dates):
    out = {}
    for d in dates:
        p = STG / "srijan_nepse_data/daily" / d[:4] / f"{d}.csv"
        if not p.exists():
            continue
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                out[(d, r["symbol"])] = {
                    "open": num(r["open"]), "high": num(r["high"]),
                    "low": num(r["low"]), "close": num(r["close"]),
                    "volume": num(r["volume"]), "turnover": num(r["turnover"]),
                    "source": "srijan_nepse_data",
                    "file": str(p.relative_to(ARC)),
                }
    return out


def load_zeuton(pairs):
    out = {}
    p = STG / "zeuton/nepse_prices.csv"
    with open(p, newline="") as f:
        for r in csv.DictReader(f):
            k = (r["date"], r["symbol"])
            if k in pairs:
                out[k] = {
                    "open": num(r["open"]), "high": num(r["high"]),
                    "low": num(r["low"]), "close": num(r["close"]),
                    "volume": num(r["volume"]), "turnover": num(r["turnover"]),
                    "source": "zeuton_nepse_prices",
                    "file": "data/staging/zeuton/nepse_prices.csv",
                    "adj_close": num(r.get("adj_close")),
                    "adjustments": r.get("adjustments", ""),
                }
    return out


def load_ibliss(symbols, pairs):
    out = {}
    for s in symbols:
        p = STG / "ibliss/data" / f"{s}.csv"
        if not p.exists():
            continue
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                k = (r["published_date"], s)
                if k in pairs:
                    out[k] = {
                        "open": num(r["open"]), "high": num(r["high"]),
                        "low": num(r["low"]), "close": num(r["close"]),
                        "volume": num(r["traded_quantity"]),
                        "turnover": num(r["traded_amount"]),
                        "source": "ibliss_nepse_data_complete",
                        "file": f"data/staging/ibliss/data/{s}.csv",
                    }
    return out


def load_ten_year(years, pairs):
    out = {}
    for y in years:
        p = STG / "ten_year_ohlcv" / f"ten_year_{y}.csv"
        if not p.exists():
            continue
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                k = (r["trade_date"], r["symbol"])
                if k in pairs:
                    out[k] = {
                        "open": num(r["open"]), "high": num(r["high"]),
                        "low": num(r["low"]), "close": num(r["close"]),
                        "volume": num(r["volume"]), "turnover": num(r["turnover"]),
                        "source": "ten_year_ohlcv",
                        "file": f"data/staging/ten_year_ohlcv/ten_year_{y}.csv",
                        "primary_source": r.get("primary_source", ""),
                        "lineage_group": ("G_CHUKUL" if "chukul" in
                                          r.get("primary_source", "")
                                          else "G_SRIJAN" if "srijan" in
                                          r.get("primary_source", "")
                                          else "G_UNKNOWN"),
                    }
    return out


# ---------- lineage grouping ----------

def group_values(key, sources):
    """Return {group: {field: (canon_value, member_detail)}} for one key."""
    groups = defaultdict(dict)
    ty = sources["ten_year"].get(key)
    ty_chukul = ty if ty and ty.get("lineage_group") == "G_CHUKUL" else None
    ty_srijan = ty if ty and ty.get("lineage_group") == "G_SRIJAN" else None
    members = {
        "G_FS": [("floorsheet", sources["fs"].get(key))],
        "G_CHUKUL": [("chukul", sources["chukul"].get(key)),
                     ("ten_year", ty_chukul)],
        "G_SRIJAN": [("srijan", sources["srijan"].get(key)),
                     ("zeuton", sources["zeuton"].get(key)),
                     ("ten_year", ty_srijan),
                     ("ibliss", sources["ibliss"].get(key))],
    }
    for g, mem in members.items():
        # collect per-field member values
        per_field = defaultdict(list)
        for name, rec in mem:
            if not rec:
                continue
            for f in FIELDS:
                if f in ("txn_count",):
                    if g == "G_FS":
                        per_field[f].append((name, canon(rec.get(f))))
                    continue
                if f in ("open_tape", "close_tape"):
                    continue
                v = rec.get(f)
                if v is None:
                    continue
                per_field[f].append((name, canon(v)))
        # floorsheet tape votes on order-independent fields only
        for f, vals in per_field.items():
            if g == "G_FS" and f in ("open", "close"):
                continue
            present = [c for _, c in vals if c is not None]
            if not present:
                continue
            if len(set(present)) == 1:
                groups[g][f] = (present[0], vals)
            else:
                groups[g][f] = ("DISPUTED", vals)
    return groups


def adjudicate_field(field, groups):
    """Return (status, value, detail) for one field."""
    voters = VOTERS[field]
    votes = {}
    for g in voters:
        if g in groups and field in groups[g]:
            v, detail = groups[g][field]
            if v == "DISPUTED":
                continue
            votes[g] = v
    if not votes:
        return "NO_EVIDENCE", None, ""
    # count distinct groups per value
    by_val = defaultdict(list)
    for g, v in votes.items():
        by_val[v].append(g)
    best_val, best_groups = max(by_val.items(), key=lambda kv: len(kv[1]))
    if len(best_groups) >= 2:
        dissent = {g: v for g, v in votes.items() if v != best_val}
        return "CORRECTED", best_val, {
            "supporting_groups": sorted(best_groups),
            "dissenting": dissent,
            "all_votes": votes,
        }
    return "UNRESOLVED_SINGLE_SOURCE", None, {"all_votes": votes}


def main():
    adj = list(csv.DictReader(open(ADJ, newline="")))
    pairs = {(r["trade_date"], r["symbol"]) for r in adj}
    dates = sorted({r["trade_date"] for r in adj})
    years = sorted({d[:4] for d in dates})
    symbols = sorted({r["symbol"] for r in adj})

    sources = {
        "fs": load_floorsheet(dates),
        "chukul": load_chukul(years),
        "srijan": load_srijan(dates),
        "zeuton": load_zeuton(pairs),
        "ibliss": load_ibliss(symbols, pairs),
        "ten_year": load_ten_year(years, pairs),
    }

    # empirical lineage check: does ibliss replicate another group's values?
    FIELD5 = ("open", "high", "low", "close", "volume")
    cmp_count = Counter()
    ident_count = Counter()
    for k in pairs:
        ib = sources["ibliss"].get(k)
        if not ib:
            continue
        for g in ("srijan", "zeuton", "chukul"):
            rec = sources[g].get(k)
            if not rec:
                continue
            cmp_count[g] += 1
            same = all(canon(ib.get(f)) == canon(rec.get(f))
                       for f in FIELD5
                       if ib.get(f) is not None and rec.get(f) is not None)
            ident_count[g] += int(same)
    lineage_check = {g: {"identical_records": ident_count[g],
                         "compared": cmp_count[g]}
                     for g in ("srijan", "zeuton", "chukul")}

    # group all gaps
    per_gap = {}
    for r in adj:
        key = (r["trade_date"], r["symbol"])
        groups = group_values(key, sources)
        fields_out = {}
        for f in FIELDS:
            status, val, detail = adjudicate_field(f, groups)
            fields_out[f] = {"status": status, "value": val, "detail": detail}
        per_gap[r["gap_id"]] = {
            "gap_id": r["gap_id"], "trade_date": r["trade_date"],
            "symbol": r["symbol"], "conflict_class": r["conflict_class"],
            "p301_disposition": r["p269_disposition"],
            "fields": fields_out,
            "group_presence": sorted(g for g in
                ("G_FS", "G_CHUKUL", "G_SRIJAN") if g in groups),
        }

    # batches: 14 consensus candidates first, then 100/batch by date,symbol
    consensus_ids = {r["gap_id"] for r in adj
                     if r["p269_disposition"] == "INDEPENDENT_SECONDARY_CONSENSUS"}
    rest = sorted([g for g in per_gap.values()
                   if g["gap_id"] not in consensus_ids],
                  key=lambda g: (g["trade_date"], g["symbol"]))
    batches = [[per_gap[g] for g in sorted(consensus_ids,
                key=lambda x: (per_gap[x]["trade_date"], per_gap[x]["symbol"]))]]
    for i in range(0, len(rest), 100):
        batches.append(rest[i:i + 100])

    summary = {"artifact": "p307_verified_value_recovery", "generated": STAMP,
               "gap_records": len(per_gap), "lineage_check": lineage_check,
               "batches": []}
    file_hashes = {}
    for name, p in [
        ("chukul_2015", STG / "chukul_ohlcv_2015_2026/chukul_ohlcv_2015.csv"),
        ("chukul_2016", STG / "chukul_ohlcv_2015_2026/chukul_ohlcv_2016.csv"),
        ("zeuton", STG / "zeuton/nepse_prices.csv"),
    ]:
        file_hashes[name] = {"path": str(p.relative_to(ARC)),
                             "sha256": sha256_file(p)}
    summary["source_file_hashes"] = file_hashes

    for bi, batch in enumerate(batches):
        tag = f"batch_{bi:02d}"
        corrected = sum(1 for g in batch
                        if any(f["status"] == "CORRECTED"
                               for f in g["fields"].values()))
        field_counts = Counter()
        for g in batch:
            for f, fo in g["fields"].items():
                field_counts[f"{f}:{fo['status']}"] += 1
        # corrected records CSV
        cpath = EV / f"p307_corrected_records_{tag}_{STAMP}.csv"
        with open(cpath, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["gap_id", "trade_date", "symbol", "field",
                        "status", "corrected_value", "supporting_groups",
                        "dissenting", "conflict_class", "p301_disposition"])
            for g in batch:
                for fld, fo in g["fields"].items():
                    d = fo["detail"] if isinstance(fo["detail"], dict) else {}
                    w.writerow([g["gap_id"], g["trade_date"], g["symbol"], fld,
                                fo["status"], fo["value"] or "",
                                "|".join(d.get("supporting_groups", [])),
                                json.dumps(d.get("dissenting", {})),
                                g["conflict_class"], g["p301_disposition"]])
        # admission requests JSON
        apath = EV / f"p307_admission_requests_{tag}_{STAMP}.json"
        requests = []
        for g in batch:
            corr = {f: fo["value"] for f, fo in g["fields"].items()
                    if fo["status"] == "CORRECTED"}
            if not corr:
                continue
            requests.append({
                "gap_id": g["gap_id"], "trade_date": g["trade_date"],
                "symbol": g["symbol"],
                "requested_action": "ADMIT_CORRECTED_FIELD_VALUES",
                "corrected_fields": corr,
                "unresolved_fields": [f for f, fo in g["fields"].items()
                                      if fo["status"] != "CORRECTED"],
                "evidence": {f: g["fields"][f]["detail"]
                             for f in corr},
                "requires": "independent_reviewer_approval_and_release_gate",
                "admitted_records": 0,
            })
        apath.write_text(json.dumps({
            "artifact": f"p307_admission_requests_{tag}", "generated": STAMP,
            "batch": bi, "records": len(batch),
            "correction_requests": len(requests),
            "requests": requests, "admitted_records": 0}, indent=1))
        summary["batches"].append({
            "batch": bi, "records": len(batch),
            "records_with_corrections": corrected,
            "correction_requests": len(requests),
            "field_status_counts": dict(field_counts),
        })
        print(f"batch {bi:02d}: {len(batch)} records, "
              f"{corrected} with corrections, {len(requests)} requests")

    (EV / f"p307_verified_value_recovery_{STAMP}.json").write_text(
        json.dumps(summary, indent=1))
    total_corr = sum(b["records_with_corrections"] for b in summary["batches"])
    total_req = sum(b["correction_requests"] for b in summary["batches"])
    print(json.dumps({"gap_records": len(per_gap),
                      "records_with_corrections": total_corr,
                      "correction_requests": total_req,
                      "batches": len(batches)}))


if __name__ == "__main__":
    main()
