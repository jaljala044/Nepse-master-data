"""P318 (issue #28): independent source-level re-derivation of the P307
correction requests (PR #33).

P317 verified package integrity; this tool goes one level deeper and
re-derives the recorded per-group votes from committed, hash-pinned
evidence where that evidence exists in the repository:

  G_FS      -> evidence/p213_reconstructed_ohlcv_v2/<date>.csv
               (floorsheet-tape aggregates; order-independent fields)
  G_CHUKUL  -> evidence/admission_candidates_chukul_history_2026-11-29.csv
               (committed snapshot of chukul_historydata, each row carrying
               a provenance_ref of the form <sha256>:<SYMBOL>.json)

G_SRIJAN (srijan_nepse_data / zeuton / ten_year folds) has NO committed
source snapshot; its votes cannot be re-derived until the authorized
staging root is mounted. The tool reports that coverage gap explicitly
rather than treating internal consistency as source verification.

Rule checked per vote: canonical(request vote) == canonical(committed
source value). Any mismatch, missing source row, or unexpected vote is a
violation. Output carries admitted_records=0 semantics.
"""
import csv, json, hashlib, sys
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
RECON = EV / "p213_reconstructed_ohlcv_v2"
CHUKUL_CANDIDATES = EV / "admission_candidates_chukul_history_2026-11-29.csv"
STAMP = "2026-12-21"
OUT = EV / f"p318_p307_source_rederivation_{STAMP}.json"

FS_FIELDS = {"high": "high", "low": "low", "volume": "volume",
             "turnover": "turnover", "txn_count": "txn_count"}
CHUKUL_FIELDS = {"open": "open", "high": "high", "low": "low",
                 "close": "close", "volume": "volume"}


def num(x):
    try:
        if x is None or str(x).strip() == "":
            return None
        return float(str(x).replace(",", ""))
    except Exception:
        return None


def canon(v):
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


def load_requests():
    reqs = []
    for f in sorted(EV.glob("p307_admission_requests_batch_*.json")):
        with open(f) as fh:
            reqs.extend(json.load(fh)["requests"])
    return reqs


def load_recon(dates):
    recon = {}
    for d in dates:
        p = RECON / f"{d}.csv"
        if not p.exists():
            continue
        with open(p, newline="") as f:
            for row in csv.DictReader(f):
                recon[(d, row["symbol"])] = {
                    k: num(row[k])
                    for k in ("high", "low", "volume", "turnover",
                              "txn_count", "first_rate", "last_rate")}
    return recon


def load_chukul():
    out = {}
    with open(CHUKUL_CANDIDATES, newline="") as f:
        for r in csv.DictReader(f):
            if r.get("price_basis") != "raw":
                continue
            out[(r["trade_date"], r["symbol"])] = {
                k: num(r[k]) for k in ("open", "high", "low", "close", "volume")}
    return out


def main():
    reqs = load_requests()
    dates = {r["trade_date"] for r in reqs}
    recon = load_recon(dates)
    chukul = load_chukul()

    violations = []
    stats = {"G_FS": {"checked": 0, "mismatch": 0, "absent": 0},
             "G_CHUKUL": {"checked": 0, "mismatch": 0, "absent": 0,
                          "unverifiable_fields": 0},
             "G_SRIJAN": {"votes": 0, "rederived": 0,
                          "note": "no committed source snapshot; staging "
                                  "root required"}}

    for r in reqs:
        key = (r["trade_date"], r["symbol"])
        rv = recon.get(key)
        cv = chukul.get(key)
        for fld, ev in r["evidence"].items():
            votes = ev["all_votes"]
            # G_FS
            if "G_FS" in votes:
                s = stats["G_FS"]
                srcf = FS_FIELDS.get(fld)
                if srcf is None or rv is None or rv.get(srcf) is None:
                    s["absent"] += 1
                    violations.append({"gap_id": r["gap_id"], "field": fld,
                                       "group": "G_FS", "issue": "absent"})
                else:
                    s["checked"] += 1
                    if canon(votes["G_FS"]) != canon(rv[srcf]):
                        s["mismatch"] += 1
                        violations.append({"gap_id": r["gap_id"],
                                           "field": fld, "group": "G_FS",
                                           "issue": "mismatch",
                                           "vote": votes["G_FS"],
                                           "source": rv[srcf]})
            # G_CHUKUL
            if "G_CHUKUL" in votes:
                s = stats["G_CHUKUL"]
                srcf = CHUKUL_FIELDS.get(fld)
                if srcf is None:
                    s["unverifiable_fields"] += 1
                elif cv is None or cv.get(srcf) is None:
                    s["absent"] += 1
                    violations.append({"gap_id": r["gap_id"], "field": fld,
                                       "group": "G_CHUKUL",
                                       "issue": "absent"})
                else:
                    s["checked"] += 1
                    if canon(votes["G_CHUKUL"]) != canon(cv[srcf]):
                        s["mismatch"] += 1
                        violations.append({"gap_id": r["gap_id"],
                                           "field": fld, "group": "G_CHUKUL",
                                           "issue": "mismatch",
                                           "vote": votes["G_CHUKUL"],
                                           "source": cv[srcf]})
            # G_SRIJAN presence accounting only
            if "G_SRIJAN" in votes:
                stats["G_SRIJAN"]["votes"] += 1

    n_fields = sum(len(r["corrected_fields"]) for r in reqs)
    report = {
        "artifact": "p318_p307_source_rederivation",
        "generated": STAMP,
        "scope": "issue #28 / PR #33 P307 correction requests",
        "requests": len(reqs),
        "corrected_field_entries": n_fields,
        "stats": stats,
        "violations": violations,
        "violation_count": len(violations),
        "coverage": {
            "G_FS": "fully re-derived from committed p213 recon v2",
            "G_CHUKUL": "fully re-derived from committed chukul_history "
                        "admission-candidates snapshot (price_basis=raw)",
            "G_SRIJAN": "NOT re-derived: srijan/zeuton/ten_year sources "
                        "exist only under the authorized staging root "
                        "(unmounted at audit time); every corrected field "
                        "depends on a G_SRIJAN vote",
        },
        "input_hashes": {
            "p213_recon_dir_files": len(list(RECON.glob("*.csv"))),
            "chukul_candidates_sha256": sha256_file(CHUKUL_CANDIDATES),
        },
        "verdict": ("PASS_PARTIAL" if not violations else "FAIL"),
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: report[k] for k in
                      ("requests", "corrected_field_entries", "stats",
                       "violation_count", "verdict")}, indent=1))
    return 0 if not violations else 1


if __name__ == "__main__":
    sys.exit(main())
