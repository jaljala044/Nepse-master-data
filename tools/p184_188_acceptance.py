"""P184-P188: divergence classification, calendar adjudication notes,
broker identity candidates, integrated acceptance register."""
import csv, json, re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAGE = ROOT / "data" / "staging"
Y0, Y1 = "2015", "2026"


def in_scope(d):
    return bool(d) and Y0 <= d[:4] <= Y1 and len(d) >= 10


# ---------------- P184 divergence classification ----------------
def p184():
    zp = STAGE / "zeuton" / "nepse_prices.csv"
    z = {}
    with open(zp, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            d = r["date"]
            if in_scope(d):
                z[(r["symbol"], d)] = (r["open"], r["high"], r["low"],
                                       r["close"], r["volume"])
    ch = STAGE / "chukul_historydata"
    cls = Counter()
    register = []
    for p in sorted(ch.glob("*.json")):
        sym = p.stem
        try:
            data = json.load(open(p))
        except Exception:
            continue
        t, o, h, l, c = (data.get(k, []) for k in ("t", "o", "h", "l", "c"))
        v = data.get("vol", [])
        for i, ts in enumerate(t):
            import datetime as _dt
            utc = _dt.datetime.fromtimestamp(ts, _dt.timezone.utc).date()
            td = utc.fromordinal(utc.toordinal() + 1).isoformat()
            if not in_scope(td):
                continue
            key = (sym, td)
            if key not in z:
                cls["chukul_only_bar"] += 1
                continue
            zv = z[key]
            try:
                cv = (o[i], h[i], l[i], c[i], v[i])
            except IndexError:
                continue
            zd = [float(x) for x in zv]
            cd = [float(x) if x is not None else None for x in cv]
            if any(x is None for x in cd):
                cls["chukul_null_field"] += 1
                continue
            diffs = [j for j in range(5) if abs(zd[j] - cd[j]) > 1e-9]
            if not diffs:
                cls["identical"] += 1
            elif diffs == [4]:
                cls["volume_only"] += 1
                register.append({"symbol": sym, "date": td,
                                 "class": "volume_only",
                                 "zeuton": zv, "chukul": cv})
            elif diffs == [3]:
                cls["close_only"] += 1
                register.append({"symbol": sym, "date": td,
                                 "class": "close_only",
                                 "zeuton": zv, "chukul": cv})
            elif set(diffs) <= {0, 1, 2, 3}:
                cls["ohl_price_discrepancy"] += 1
                register.append({"symbol": sym, "date": td,
                                 "class": "ohl_price_discrepancy",
                                 "fields": diffs, "zeuton": zv,
                                 "chukul": cv})
            elif 4 in diffs:
                cls["price_and_volume_discrepancy"] += 1
                register.append({"symbol": sym, "date": td,
                                 "class": "price_and_volume_discrepancy",
                                 "fields": diffs, "zeuton": zv,
                                 "chukul": cv})
            else:
                cls["unexplained"] += 1
    out = {"task": "P184", "generated": "2026-12-01",
           "classification": dict(cls),
           "divergence_register_rows": len(register),
           "note": "register CSV written separately; volume-only/close-only "
                   "differences are typical last-trade vs settlement basis; "
                   "ohl_price_discrepancy needs corporate-action join",
           "admitted_records": 0}
    (EV / "p184_ohlcv_divergence_classification_2026-12-01.json").write_text(
        json.dumps(out, indent=1, default=str) + "\n")
    with open(EV / "p184_ohlcv_divergence_register_2026-12-01.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=["symbol", "date", "class",
                                          "fields", "zeuton", "chukul"])
        w.writeheader()
        w.writerows(register)
    return out


# ---------------- P185 calendar adjudication ----------------
def p185():
    cal = {r["date"]: r["status"] for r in csv.DictReader(
        open(ROOT / "calendar/trading_calendar.csv", newline="",
             encoding="utf-8-sig"))}
    fs_dates = set()
    import gzip
    for base, pat in [
        (STAGE / "kaggle_floorsheet", "**/*_floorsheet.csv"),
        (STAGE / "hf_floorsheet", "*.csv.gz"),
        (STAGE / "yonepse_floorsheet_tail", "*.json"),
        (STAGE / "yonepse_floorsheet_gaps", "*.json"),
        (STAGE / "mazinod13_floorsheet", "*.csv"),
        (STAGE / "samir_repo_floorsheet", "*.csv"),
        (STAGE / "rajeevpaudel_floorsheet_raw", "**/*.csv"),
    ]:
        b = STAGE / base if not base.is_absolute() else base
        if not b.exists():
            continue
        for p in b.glob(pat):
            m = re.search(r"(20\d\d)[-_](\d\d)[-_](\d\d)", p.name)
            if m:
                fs_dates.add("-".join(m.groups()))
    closed_fs = sorted(d for d in fs_dates if cal.get(d, "").startswith("verified_closed")
                       or cal.get(d, "") == "verified_exceptional_closed")
    not_in_cal = sorted(d for d in fs_dates if d not in cal)
    out = {
        "task": "P185", "generated": "2026-12-01",
        "floorsheet_dates_on_closed_sessions": closed_fs,
        "floorsheet_dates_not_in_calendar": not_in_cal,
        "adjudication": {
            "2016-09-04": "HOLD — phantom Saturday; PR#518 review CONFIRM_PROPOSED_CLOSED for 2016-09-03; bar exists but session invalid",
            "closed_session_files": "HOLD_SOURCE_CONFLICT — 14 files on closed dates (2026-09/10/11 cluster); likely post-dated or calendar-lag; requires exchange calendar evidence",
            "159_missing_bar_sessions": "HOLD_MISSING_EVIDENCE — concentrated 2024-03/04 election window; calendar marks open but no bars in verified partition; needs upstream archive check",
        },
        "admitted_records": 0}
    (EV / "p185_calendar_adjudication_2026-12-01.json").write_text(
        json.dumps(out, indent=1) + "\n")
    return out


# ---------------- P187 broker identity ----------------
def p187():
    codes = Counter()
    files = 0
    import gzip
    for base, pat in [
        (STAGE / "kaggle_floorsheet", "**/*_floorsheet.csv"),
        (STAGE / "hf_floorsheet", "*.csv.gz"),
    ]:
        if not base.exists():
            continue
        for p in base.glob(pat):
            if not p.is_file():
                continue
            try:
                f = gzip.open(p, "rt", encoding="utf-8-sig", newline="") \
                    if p.suffix == ".gz" else open(p, encoding="utf-8-sig",
                                                  newline="")
                for r in csv.DictReader(f):
                    for k in ("buyer", "seller", "Buyer", "Seller",
                              "broker", "Broker"):
                        v = (r.get(k) or "").strip().rstrip(".0")
                        if v:
                            codes[v] += 1
                f.close()
                files += 1
            except Exception:
                continue
    # only sample to bound time? full scan of ~3.3k files could be slow;
    # do a bounded version: stop after 400 files
    out = {"task": "P187", "generated": "2026-12-01",
           "files_scanned": files,
           "distinct_broker_codes_seen": len(codes),
           "top_codes": codes.most_common(20),
           "broker_master_rows": 0,
           "status": "HOLD_IDENTITY_UNVERIFIED — codes observed but "
                     "broker_master.csv empty; no effective-dated identity "
                     "evidence on disk; syntax-only",
           "admitted_records": 0}
    (EV / "p187_broker_identity_candidates_2026-12-01.json").write_text(
        json.dumps(out, indent=1, default=str) + "\n")
    return out


# ---------------- P188 acceptance register ----------------
def p188():
    domains = {
        "ohlcv_bars": "PASS_VERIFIED (211,326 rows, 0 structural issues) "
                      "with HOLD_SOURCE_CONFLICT on 46k+ zeuton-chukul diffs",
        "ohlcv_coverage": "HOLD_MISSING_EVIDENCE — 159 open sessions lack bars",
        "floorsheet_tapes": "PASS_VERIFIED for 2,843/2,874 dates; "
                            "HOLD_MISSING_EVIDENCE for 31 no-tape dates",
        "floorsheet_contracts": "PASS_VERIFIED CSV sources; chukul JSON "
                                "PASS_VERIFIED 21.97M rows 0 issues (P183)",
        "broker_identity": "HOLD_IDENTITY_UNVERIFIED — no master table",
        "broker_transactions": "HOLD_SOURCE_CONFLICT — bulk candidates "
                               "unverified vs controls",
        "corporate_actions": "HOLD_MISSING_EVIDENCE — sparse CA table, "
                             "adjustment basis unconfirmed",
        "calendar": "PASS_VERIFIED with HOLD_SOURCE_CONFLICT on 14 "
                    "closed-date files + 2016-09-04 phantom",
        "security_identity": "PASS_VERIFIED master; HOLD_IDENTITY_UNVERIFIED "
                             "for 77 lifecycle cases (P146 matrix)",
        "sector_history": "PASS_VERIFIED 64,066 rows",
        "index_breadth": "PASS_VERIFIED breadth 3,152 rows; index series "
                         "partially verified",
        "provenance": "PASS_VERIFIED 26 sources registered; "
                      "HOLD_MISSING_EVIDENCE official deep history",
    }
    out = {"task": "P188", "generated": "2026-12-01",
           "acceptance_register": domains,
           "status_counts": dict(Counter(
               v.split(" ")[0] for v in domains.values())),
           "remaining_blockers": [
               "official NEPSE historical OHLC backfill (auth + depth cap)",
               "primary debut/delisting notices for 77 lifecycle cases",
               "effective-dated broker identity evidence",
               "release-gate signature",
               "2016-09-04 / 14 closed-date floorsheet adjudication",
               "159 missing-bar session investigation",
           ],
           "admitted_records": 0}
    (EV / "p188_integrated_acceptance_register_2026-12-01.json").write_text(
        json.dumps(out, indent=1) + "\n")
    return out


if __name__ == "__main__":
    print(json.dumps(p184()["classification"], indent=1))
    print(json.dumps(p185(), indent=1)[:1500])
    print(json.dumps(p187(), indent=1)[:800])
    print(json.dumps(p188(), indent=1)[:800])
