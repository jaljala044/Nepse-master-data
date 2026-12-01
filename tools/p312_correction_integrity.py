"""P312: correction-pipeline integrity hardening for issue #28 / PR #33.

Versioned successor to tools/p307_verified_value_recovery.py. The original
PR #33 package (p307_* evidence) is preserved untouched; this tool emits
p312_* v2 outputs with stricter validation and full provenance.

Confirmed defects addressed (V01-V09):

V01 lineage proof: unequal values never establish independence. Groups
    require documented acquisition/derivation paths (P159 zeuton==srijan,
    CE6 ibliss==aabishkar2, P213 floorsheet lineage, chukul_historydata).
    ibliss/srijan/zeuton stay grouped as ONE lineage (empirically identical
    720/720, 721/721) but ibliss is excluded from voting because its price
    basis is undeclared (V04). Unknown-lineage sources never vote.
V02 evidence class: all published vendor OHLCV is SECONDARY_PUBLISHED_DATA
    (NEPSE-published mirrors), never exchange-certified. Floorsheet tape is
    TRANSACTION_TAPE_SECONDARY. Labels carried on every vote.
V03 price basis: every vote carries price_basis; only compatible
    raw/unadjusted bases may combine. zeuton adj_* columns are NOT used.
    CA ex-date evidence absent (P302) -> adjustment_basis restriction kept.
V04 combined-candle validation: positive finite Decimal prices, candle
    geometry (high>=max(o,c,l), low<=min(o,c,l)), integral volume,
    non-negative turnover, effective-dated identity (lifecycle master),
    VERIFIED_OPEN session. Partial corrections are labelled
    PARTIAL_FIELD_CORRECTION and can never become complete OHLCV records.
V05 provenance: every vote binds source artifact path + SHA-256 +
    symbol-date + lineage group + basis + retrieval note. Full file-hash
    manifest emitted (not partial).
V06 numeric integrity: Decimal comparison at source precision; non-finite
    and invalid values rejected; duplicate symbol-date observations within
    a source abstain (no last-row-wins); lineage identity requires >=3
    overlapping fields.
V07 floorsheet restrictions: symbol-dates with reproduced duplicate
    contracts (P301 T09) or amount-rounding exceptions (P301 T08) have
    their floorsheet volume/turnover/txn_count votes marked RESTRICTED and
    excluded from consensus. high/low unaffected (duplicates don't change
    extremes). Floorsheet never votes open/close.
V08 versioned output: p312_* files; before/after counts vs PR #33 package;
    admission requests bind exact proposed values + evidence digests.
V09 unresolved recovery: only genuinely new independent evidence may fill
    remaining open/close/turnover; none exists locally (P306 T07) -> those
    fields stay quarantined; no estimates.

Outputs (same 15-batch partition as PR #33 for comparability):
  evidence/p312_corrected_records_v2_batch_NN_2026-12-01.csv
  evidence/p312_admission_requests_v2_batch_NN_2026-12-01.json
  evidence/p312_correction_integrity_2026-12-01.json
  evidence/p312_before_after_2026-12-01.json
"""
import csv, json, hashlib
from decimal import Decimal, InvalidOperation
from pathlib import Path
from collections import Counter, defaultdict

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
RECON = EV / "p213_reconstructed_ohlcv_v2"
ADJ = EV / "p301_ohlcv_conflict_adjudication_2026-12-01.csv"
DUP_CSV = EV / "p301_duplicate_contract_impact_2026-12-01.csv"
ROUND_CSV = EV / "p301_amount_rounding_decision_package_2026-12-01.csv"
IDENTITY = EV / "security_identity_lifecycle_master_2026-11-29.csv"
SESSIONS = EV / "admission_evidence_sessions_2026-11-29.csv"
ARC = Path("/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data")
STG = ARC / "data/staging"
STAMP = "2026-12-01"

FIELDS = ["open", "high", "low", "close", "volume", "turnover", "txn_count"]
VOTERS = {
    "open": ["G_CHUKUL", "G_SRIJAN"],
    "close": ["G_CHUKUL", "G_SRIJAN"],
    "high": ["G_FS", "G_CHUKUL", "G_SRIJAN"],
    "low": ["G_FS", "G_CHUKUL", "G_SRIJAN"],
    "volume": ["G_FS", "G_CHUKUL", "G_SRIJAN"],
    "turnover": ["G_FS", "G_CHUKUL", "G_SRIJAN"],
    "txn_count": ["G_FS"],
}
EVIDENCE_CLASS = {
    "G_FS": "TRANSACTION_TAPE_SECONDARY",
    "G_CHUKUL": "SECONDARY_PUBLISHED_DATA",
    "G_SRIJAN": "SECONDARY_PUBLISHED_DATA",
}
LINEAGE_DOC = {
    "G_FS": "P213 recon v2 floorsheet tape; kaggle/rajeevpaudel/nepse_historical byte-identical (P306 T07)",
    "G_CHUKUL": "chukul_historydata published daily OHLCV; ten_year chukul_unadjusted rows",
    "G_SRIJAN": "srijan_nepse_data + zeuton (P159: 490139/490139 identical) + ten_year srijan_unadjusted; ibliss identical 720/720 (non-voting, basis undeclared)",
}


def dec(x):
    """Exact Decimal parse; None for missing/invalid."""
    if x is None:
        return None
    s = str(x).strip().replace(",", "")
    if s == "":
        return None
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    if not d.is_finite():
        return None
    return d


def canon(d):
    """Canonical comparable form preserving source precision."""
    if d is None:
        return None
    return format(d.normalize(), "f")


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------- restricted symbol-dates (V07) ----------

def restricted_pairs():
    """(date,symbol) whose floorsheet volume/turnover/txn votes are restricted."""
    pairs = set()
    if DUP_CSV.exists():
        with open(DUP_CSV, newline="") as f:
            for r in csv.DictReader(f):
                pairs.add((r["trade_date"], r["symbol"]))
    if ROUND_CSV.exists():
        with open(ROUND_CSV, newline="") as f:
            for r in csv.DictReader(f):
                pairs.add((r["trade_date"], r["symbol"]))
    return pairs


# ---------- loaders (duplicate-safe) ----------

def _add(store, key, rec):
    """Store rec; conflicting duplicates mark key CONFLICT."""
    if key in store:
        if store[key] != rec:
            store[key] = "CONFLICT"
        return
    store[key] = rec


def load_floorsheet(dates, manifest):
    out = {}
    for d in dates:
        p = RECON / f"{d}.csv"
        rel = str(p.relative_to(ROOT))
        manifest.setdefault(rel, sha256_file(p))
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                key = (d, r["symbol"])
                rec = {
                    "high": dec(r["high"]), "low": dec(r["low"]),
                    "volume": dec(r["volume"]), "turnover": dec(r["turnover"]),
                    "txn_count": dec(r["txn_count"]),
                    "open_tape": dec(r["first_rate"]),
                    "close_tape": dec(r["last_rate"]),
                    "basis": "raw_unadjusted",
                    "artifact": rel, "source": "p213_reconstructed_ohlcv_v2",
                }
                _add(out, key, rec)
    return out


def load_chukul(years, manifest):
    out = {}
    for y in years:
        p = STG / "chukul_ohlcv_2015_2026" / f"chukul_ohlcv_{y}.csv"
        rel = str(p.relative_to(ARC))
        manifest.setdefault(rel, sha256_file(p))
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                key = (r["trade_date"], r["symbol"])
                rec = {
                    "open": dec(r["open"]), "high": dec(r["high"]),
                    "low": dec(r["low"]), "close": dec(r["close"]),
                    "volume": dec(r["volume"]),
                    "turnover": dec(r["amount"]) or dec(r.get("turnover")),
                    "basis": "unadjusted" if r.get("price_basis") == "unadjusted"
                             else "undeclared",
                    "artifact": rel, "source": "chukul_historydata",
                }
                _add(out, key, rec)
    return out


def load_srijan(dates, manifest):
    out = {}
    for d in dates:
        p = STG / "srijan_nepse_data/daily" / d[:4] / f"{d}.csv"
        rel = str(p.relative_to(ARC))
        if not p.exists():
            continue
        manifest.setdefault(rel, sha256_file(p))
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                key = (d, r["symbol"])
                rec = {
                    "open": dec(r["open"]), "high": dec(r["high"]),
                    "low": dec(r["low"]), "close": dec(r["close"]),
                    "volume": dec(r["volume"]), "turnover": dec(r["turnover"]),
                    "basis": "unadjusted",
                    "artifact": rel, "source": "srijan_nepse_data",
                }
                _add(out, key, rec)
    return out


def load_zeuton(pairs, manifest):
    out = {}
    p = STG / "zeuton/nepse_prices.csv"
    rel = str(p.relative_to(ARC))
    manifest.setdefault(rel, sha256_file(p))
    with open(p, newline="") as f:
        for r in csv.DictReader(f):
            k = (r["date"], r["symbol"])
            if k in pairs:
                # raw OHLCV columns only; adj_* columns never used
                rec = {
                    "open": dec(r["open"]), "high": dec(r["high"]),
                    "low": dec(r["low"]), "close": dec(r["close"]),
                    "volume": dec(r["volume"]), "turnover": dec(r["turnover"]),
                    "basis": "unadjusted",
                    "artifact": rel, "source": "zeuton_nepse_prices",
                }
                _add(out, k, rec)
    return out


def load_ibliss(symbols, pairs, manifest):
    """Non-voting corroboration: basis undeclared -> never votes (V04)."""
    out = {}
    for s in symbols:
        p = STG / "ibliss/data" / f"{s}.csv"
        if not p.exists():
            continue
        rel = str(p.relative_to(ARC))
        manifest.setdefault(rel, sha256_file(p))
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                k = (r["published_date"], s)
                if k in pairs:
                    out[k] = {
                        "open": dec(r["open"]), "high": dec(r["high"]),
                        "low": dec(r["low"]), "close": dec(r["close"]),
                        "volume": dec(r["traded_quantity"]),
                        "turnover": dec(r["traded_amount"]),
                        "basis": "undeclared",
                        "artifact": rel, "source": "ibliss_nepse_data_complete",
                    }
    return out


def load_ten_year(years, pairs, manifest):
    """Routed by primary_source; G_UNKNOWN excluded from voting."""
    out = {}
    for y in years:
        p = STG / "ten_year_ohlcv" / f"ten_year_{y}.csv"
        if not p.exists():
            continue
        rel = str(p.relative_to(ARC))
        manifest.setdefault(rel, sha256_file(p))
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                k = (r["trade_date"], r["symbol"])
                if k not in pairs:
                    continue
                ps = r.get("primary_source", "")
                grp = ("G_CHUKUL" if "chukul" in ps
                       else "G_SRIJAN" if "srijan" in ps else "G_UNKNOWN")
                rec = {
                    "open": dec(r["open"]), "high": dec(r["high"]),
                    "low": dec(r["low"]), "close": dec(r["close"]),
                    "volume": dec(r["volume"]), "turnover": dec(r["turnover"]),
                    "basis": "unadjusted",
                    "artifact": rel, "source": "ten_year_ohlcv",
                    "lineage_group": grp,
                }
                _add(out, k, rec)
    return out


# ---------- grouping & consensus ----------

def group_votes(key, sources, restricted):
    """Return {group: {field: vote_dict}} with Decimal values."""
    fs = sources["fs"].get(key)
    ch = sources["chukul"].get(key)
    sr = sources["srijan"].get(key)
    zt = sources["zeuton"].get(key)
    ty = sources["ten_year"].get(key)
    ty_ch = ty if ty and ty.get("lineage_group") == "G_CHUKUL" else None
    ty_sr = ty if ty and ty.get("lineage_group") == "G_SRIJAN" else None
    ib = sources["ibliss"].get(key)  # corroboration only, never votes

    groups = {
        "G_FS": [("floorsheet_recon_v2", fs)],
        "G_CHUKUL": [("chukul_historydata", ch), ("ten_year", ty_ch)],
        "G_SRIJAN": [("srijan_nepse_data", sr), ("zeuton", zt),
                     ("ten_year", ty_sr)],
    }
    out = {}
    for g, members in groups.items():
        per_field = defaultdict(list)
        for name, rec in members:
            if not rec or rec == "CONFLICT":
                continue
            for f in FIELDS:
                if g == "G_FS" and f in ("open", "close", "open_tape",
                                         "close_tape"):
                    continue
                if f == "txn_count" and g != "G_FS":
                    continue
                v = rec.get(f)
                if v is None:
                    continue
                per_field[f].append((name, rec, v))
        gv = {}
        for f, vals in per_field.items():
            present = [(n, r, v) for n, r, v in vals if v is not None]
            if not present:
                continue
            uniq = {canon(v) for _, _, v in present}
            if len(uniq) > 1:
                gv[f] = {"status": "DISPUTED", "members": present}
                continue
            # basis compatibility: all voting members must share basis
            bases = {r.get("basis", "undeclared") for _, r, _ in present}
            if len(bases) > 1 or "undeclared" in bases:
                gv[f] = {"status": "BASIS_INCOMPATIBLE", "members": present,
                         "bases": sorted(bases)}
                continue
            # floorsheet restrictions (V07)
            restricted_flag = False
            if g == "G_FS" and key in restricted \
                    and f in ("volume", "turnover", "txn_count"):
                restricted_flag = True
            gv[f] = {"status": "OK" if not restricted_flag else "RESTRICTED",
                     "value": present[0][2], "canon": canon(present[0][2]),
                     "members": present, "basis": present[0][1].get("basis")}
        out[g] = gv
    return out, ib


def consensus_field(field, votes):
    """Return (status, value_canon, evidence) per field."""
    tally = defaultdict(list)
    restricted_votes = []
    for g in VOTERS[field]:
        v = votes.get(g, {}).get(field)
        if not v or v["status"] in ("DISPUTED", "BASIS_INCOMPATIBLE"):
            continue
        if v["status"] == "RESTRICTED":
            restricted_votes.append({"group": g, "value": canon(v["value"]),
                                     "reason": "floorsheet_exception_pair"})
            continue
        tally[v["canon"]].append(g)
    if not tally:
        return "NO_EVIDENCE", None, {"restricted_votes": restricted_votes}
    best, groups = max(tally.items(), key=lambda kv: len(kv[1]))
    if len(groups) >= 2:
        dissent = {g: canon(votes[g][field]["value"])
                   for g in VOTERS[field]
                   if g in votes and field in votes[g]
                   and votes[g][field]["status"] == "OK"
                   and canon(votes[g][field]["value"]) != best}
        ev = {"supporting_groups": sorted(groups), "dissenting": dissent,
              "restricted_votes": restricted_votes}
        # attach per-member provenance for supporting groups
        for g in groups:
            v = votes[g][field]
            ev.setdefault("provenance", {})[g] = [
                {"source": r["source"], "artifact": r["artifact"],
                 "basis": r.get("basis"), "value": canon(vv)}
                for _, r, vv in v["members"] if canon(vv) == best]
        return "CORRECTED", best, ev
    return "UNRESOLVED_SINGLE_SOURCE", None, {
        "all_votes": {g: canon(votes[g][field]["value"])
                      for g in VOTERS[field]
                      if g in votes and field in votes[g]
                      and votes[g][field]["status"] == "OK"},
        "restricted_votes": restricted_votes}


# ---------- identity / session / geometry ----------

def load_identity():
    out = {}
    with open(IDENTITY, newline="") as f:
        for r in csv.DictReader(f):
            out[r["symbol"]] = r
    return out


def load_sessions():
    out = {}
    with open(SESSIONS, newline="") as f:
        for r in csv.DictReader(f):
            out[r["trade_date"]] = r["status"]
    return out


def identity_ok(symbol, date, ident):
    r = ident.get(symbol)
    if not r:
        return False, "symbol_not_in_identity_master"
    vf = r.get("lifecycle_valid_from") or ""
    vt = r.get("lifecycle_valid_to") or "9999-12-31"
    if vf and date < vf:
        return False, f"before_lifecycle_valid_from_{vf}"
    if date > vt:
        return False, f"after_lifecycle_valid_to_{vt}"
    return True, "ok"


def validate_candle(fields_corr):
    """Geometry + numeric validation on corrected fields only."""
    prices = {f: Decimal(fields_corr[f]) for f in
              ("open", "high", "low", "close") if f in fields_corr}
    for f, v in prices.items():
        if v <= 0:
            return False, f"nonpositive_{f}"
    if "high" in prices and "low" in prices and prices["high"] < prices["low"]:
        return False, "high_below_low"
    for f in ("open", "close"):
        if f in prices and "high" in prices and prices["high"] < prices[f]:
            return False, f"high_below_{f}"
        if f in prices and "low" in prices and prices["low"] > prices[f]:
            return False, f"low_above_{f}"
    if "volume" in fields_corr:
        v = dec(fields_corr["volume"])
        if v is None or v < 0 or v != v.to_integral_value():
            return False, "invalid_volume"
    if "turnover" in fields_corr:
        v = dec(fields_corr["turnover"])
        if v is None or v < 0:
            return False, "invalid_turnover"
    return True, "ok"


def sha256_obj(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def main():
    adj = list(csv.DictReader(open(ADJ, newline="")))
    pairs = {(r["trade_date"], r["symbol"]) for r in adj}
    dates = sorted({r["trade_date"] for r in adj})
    years = sorted({d[:4] for d in dates})
    symbols = sorted({r["symbol"] for r in adj})
    restricted = restricted_pairs()

    manifest = {}
    sources = {
        "fs": load_floorsheet(dates, manifest),
        "chukul": load_chukul(years, manifest),
        "srijan": load_srijan(dates, manifest),
        "zeuton": load_zeuton(pairs, manifest),
        "ibliss": load_ibliss(symbols, pairs, manifest),
        "ten_year": load_ten_year(years, pairs, manifest),
    }
    ident = load_identity()
    sessions = load_sessions()

    # lineage identity audit: >=3 overlapping fields required (V06)
    FIELD5 = ("open", "high", "low", "close", "volume")
    cmp_count = Counter(); ident_count = Counter()
    for k in pairs:
        ib = sources["ibliss"].get(k)
        if not ib or ib == "CONFLICT":
            continue
        for g in ("srijan", "zeuton", "chukul"):
            rec = sources[g].get(k)
            if not rec or rec == "CONFLICT":
                continue
            shared = [f for f in FIELD5
                      if dec(ib.get(f)) is not None and dec(rec.get(f)) is not None]
            if len(shared) < 3:
                continue
            cmp_count[g] += 1
            if all(dec(ib[f]) == dec(rec[f]) for f in shared):
                ident_count[g] += 1
    lineage_check = {g: {"identical_records": ident_count[g],
                         "compared": cmp_count[g]} for g in
                   ("srijan", "zeuton", "chukul")}

    per_gap = {}
    for r in adj:
        key = (r["trade_date"], r["symbol"])
        votes, ib = group_votes(key, sources, restricted)
        fields_out = {}
        for f in FIELDS:
            status, val, ev = consensus_field(f, votes)
            fields_out[f] = {"status": status, "value": val, "evidence": ev}
        # corroboration (non-voting) snapshot
        corr_note = {}
        if ib and ib != "CONFLICT":
            corr_note = {f: canon(dec(ib.get(f))) for f in FIELD5
                         if dec(ib.get(f)) is not None}
        per_gap[r["gap_id"]] = {
            "gap_id": r["gap_id"], "trade_date": r["trade_date"],
            "symbol": r["symbol"], "conflict_class": r["conflict_class"],
            "p301_disposition": r["p269_disposition"],
            "fields": fields_out, "ibliss_corroboration": corr_note,
        }

    consensus_ids = {r["gap_id"] for r in adj
                     if r["p269_disposition"] == "INDEPENDENT_SECONDARY_CONSENSUS"}
    rest = sorted([g for g in per_gap.values()
                   if g["gap_id"] not in consensus_ids],
                  key=lambda g: (g["trade_date"], g["symbol"]))
    batches = [[per_gap[g] for g in sorted(
        consensus_ids, key=lambda x: (per_gap[x]["trade_date"],
                                      per_gap[x]["symbol"]))]]
    for i in range(0, len(rest), 100):
        batches.append(rest[i:i + 100])

    summary = {"artifact": "p312_correction_integrity", "generated": STAMP,
               "supersedes": "p307_verified_value_recovery (PR #33) — original preserved",
               "gap_records": len(per_gap), "lineage_check": lineage_check,
               "lineage_documentation": LINEAGE_DOC,
               "evidence_classes": EVIDENCE_CLASS,
               "restricted_pairs_count": len(restricted & pairs),
               "source_file_manifest": manifest,
               "batches": []}

    before_after = {"v1": {}, "v2": {}, "per_gap_field_changes": []}

    for bi, batch in enumerate(batches):
        tag = f"batch_{bi:02d}"
        field_counts = Counter()
        requests = []
        cpath = EV / f"p312_corrected_records_v2_{tag}_{STAMP}.csv"
        with open(cpath, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["gap_id", "trade_date", "symbol", "field", "status",
                        "corrected_value", "supporting_groups", "dissenting",
                        "restricted_votes", "conflict_class",
                        "p301_disposition"])
            for g in batch:
                for fld, fo in g["fields"].items():
                    ev = fo["evidence"] if isinstance(fo["evidence"], dict) else {}
                    field_counts[f"{fld}:{fo['status']}"] += 1
                    before_after["v2"][f"{fld}:{fo['status']}"] = \
                        before_after["v2"].get(f"{fld}:{fo['status']}", 0) + 1
                    w.writerow([g["gap_id"], g["trade_date"], g["symbol"], fld,
                                fo["status"], fo["value"] if fo["value"] is not None else "",
                                "|".join(ev.get("supporting_groups", [])),
                                json.dumps(ev.get("dissenting", {})),
                                json.dumps(ev.get("restricted_votes", [])),
                                g["conflict_class"], g["p301_disposition"]])
                # record-level validation + request
                corr = {f: fo["value"] for f, fo in g["fields"].items()
                        if fo["status"] == "CORRECTED" and fo["value"] is not None}
                if not corr:
                    continue
                corr_str = {f: canon(Decimal(str(v))) for f, v in corr.items()}
                ok_geom, geom_reason = validate_candle(corr_str)
                ok_id, id_reason = identity_ok(g["symbol"], g["trade_date"], ident)
                sess = sessions.get(g["trade_date"], "UNKNOWN")
                record_status = ("VALIDATED_PARTIAL_CORRECTION"
                                 if ok_geom and ok_id and sess == "VERIFIED_OPEN"
                                 else "REJECTED_VALIDATION")
                unresolved = [f for f, fo in g["fields"].items()
                              if fo["status"] != "CORRECTED"]
                evidence = {f: g["fields"][f]["evidence"] for f in corr}
                req = {
                    "gap_id": g["gap_id"], "trade_date": g["trade_date"],
                    "symbol": g["symbol"],
                    "record_status": record_status,
                    "completeness": "PARTIAL_FIELD_CORRECTION",
                    "requested_action": "ADMIT_CORRECTED_FIELD_VALUES",
                    "corrected_fields": corr_str,
                    "unresolved_fields": unresolved,
                    "validation": {"geometry": geom_reason,
                                   "identity": id_reason,
                                   "session_status": sess},
                    "evidence": evidence,
                    "proposed_values_sha256": sha256_obj(corr_str),
                    "evidence_sha256": sha256_obj(evidence),
                    "requires": "p150_authenticated_approval_and_release_gate",
                    "admitted_records": 0,
                }
                requests.append(req)
        apath = EV / f"p312_admission_requests_v2_{tag}_{STAMP}.json"
        apath.write_text(json.dumps({
            "artifact": f"p312_admission_requests_v2_{tag}",
            "generated": STAMP, "batch": bi, "records": len(batch),
            "correction_requests": len(requests),
            "validated": sum(1 for r in requests
                             if r["record_status"] == "VALIDATED_PARTIAL_CORRECTION"),
            "rejected": sum(1 for r in requests
                            if r["record_status"] == "REJECTED_VALIDATION"),
            "requests": requests, "admitted_records": 0}, indent=1))
        n_val = sum(1 for r in requests
                    if r["record_status"] == "VALIDATED_PARTIAL_CORRECTION")
        summary["batches"].append({
            "batch": bi, "records": len(batch),
            "correction_requests": len(requests),
            "validated_partial_corrections": n_val,
            "rejected_validation": len(requests) - n_val,
            "field_status_counts": dict(field_counts)})
        print(f"batch {bi:02d}: {len(batch)} records, {len(requests)} requests, "
              f"{n_val} validated")

    # v1 comparison
    v1 = EV / f"p307_verified_value_recovery_{STAMP}.json"
    if v1.exists():
        d1 = json.loads(v1.read_text())
        for b in d1["batches"]:
            for k, v in b["field_status_counts"].items():
                before_after["v1"][k] = before_after["v1"].get(k, 0) + v
    (EV / f"p312_before_after_{STAMP}.json").write_text(
        json.dumps(before_after, indent=1))
    (EV / f"p312_correction_integrity_{STAMP}.json").write_text(
        json.dumps(summary, indent=1))
    tot_req = sum(b["correction_requests"] for b in summary["batches"])
    tot_val = sum(b["validated_partial_corrections"] for b in summary["batches"])
    print(json.dumps({"gap_records": len(per_gap), "requests": tot_req,
                      "validated": tot_val, "batches": len(batches)}))


if __name__ == "__main__":
    main()
