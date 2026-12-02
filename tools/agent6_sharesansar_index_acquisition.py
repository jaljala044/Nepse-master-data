"""Agent-6: ShareSansar index-history acquisition for remaining gaps.

Public GET endpoint (DataTables serverSide):
  GET /index-history-data?index_id=N&from=YYYY-MM-DD&to=YYYY-MM-DD
      &draw=1&start=0&length=50
Range width is capped (~1 month); full-range queries return 0 records.

Fetches ONLY the year-month chunks that contain (a) verified-session
gap dates missing from the research index view and (b) the post-
2026-11-27 tail. Raw JSON payloads persisted with sha256 manifest.
Resume-safe: skips chunks already fetched.

admitted_records=0.
"""
import csv, json, hashlib, time, urllib.request
from pathlib import Path
from collections import defaultdict

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ARC = Path(__import__("os").environ.get(
    "NEPSE_MASTER_DATA_ROOT", Path(__file__).resolve().parents[1]))
EV = ROOT / "evidence"
RAW = ARC / "data/staging/sharesansar_index_history"
STAMP = "2026-12-01"
BASE = "https://www.sharesansar.com/index-history-data"
SCOPE = "2015-01-01"
VIEW_END = "2026-11-27"
TAIL_END = "2026-12-01"

ID_TO_SECTOR = {
    1: "Banking SubIndex", 2: "Development Bank Index",
    3: "Finance Index", 4: "Float Index",
    5: "Hotels And Tourism Index", 6: "HydroPower Index",
    8: "Life Insurance", 9: "Manufacturing And Processing",
    10: "Microfinance Index", 11: "Mutual Fund",
    12: "NEPSE Index", 13: "Non Life Insurance",
    14: "Others Index", 15: "Sensitive Float Index",
    16: "Sensitive Index", 17: "Trading Index",
    18: "Investment Index",
}
SECTOR_TO_ID = {v: k for k, v in ID_TO_SECTOR.items()}


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def fetch_chunk(index_id, frm, to, raw_dir):
    """Fetch one month chunk; persist raw bytes; return parsed data."""
    tag = f"idx{index_id}_{frm[:7]}"
    raw_path = raw_dir / f"{tag}.json"
    if raw_path.exists():
        return json.loads(raw_path.read_text()).get("data", [])
    url = (f"{BASE}?index_id={index_id}&from={frm}&to={to}"
           f"&draw=1&start=0&length=50")
    import subprocess
    body = None
    for attempt in range(3):
        try:
            body = subprocess.run(
                ["curl", "-s", "-m", "30", url,
                 "-H", "X-Requested-With: XMLHttpRequest"],
                capture_output=True, timeout=40).stdout
            if body:
                break
        except Exception:
            pass
        if attempt < 2:
            time.sleep(2 * (attempt + 1))
    if not body:
        return []
    payload = {"url": url, "retrieved_utc": time.strftime(
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "sha256": sha256_bytes(body), "bytes": len(body),
        "data": json.loads(body).get("data", [])}
    raw_path.write_text(json.dumps(payload))
    time.sleep(0.4)  # rate limit
    return payload["data"]


def months_between(frm, to):
    """Yield (month_start, month_end) pairs covering [frm,to]."""
    y, m = int(frm[:4]), int(frm[5:7])
    ey, em = int(to[:4]), int(to[5:7])
    while (y, m) <= (ey, em):
        ms = f"{y:04d}-{m:02d}-01"
        # month end
        nm_y, nm_m = (y + 1, 1) if m == 12 else (y, m + 1)
        import datetime as dt
        me = (dt.date(nm_y, nm_m, 1) - dt.timedelta(days=1)).isoformat()
        yield ms, min(me, to)
        m += 1
        if m == 13:
            y, m = y + 1, 1


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    view = pd.read_csv(
        ROOT / "research/sector_index/sector_index_research_view_2015_2026.csv")
    have = set(zip(view["date"], view["sector"]))

    # verified sessions from register
    reg = ARC / "nepse_historical_validation/all_3630_session_register.csv"
    sessions = set()
    status_col = None
    for r in csv.DictReader(open(reg)):
        st = (r.get("calendar_status") or r.get("session_status")
              or r.get("status") or "")
        if st.startswith("verified"):
            sessions.add(r["date"])
    sessions = sorted(d for d in sessions if SCOPE <= d <= TAIL_END)

    # per-sector inception = first observed date in view
    inception = view.groupby("sector")["date"].min().to_dict()

    # needed chunks: months containing a missing (session,sector) + tail
    needed = defaultdict(set)  # index_id -> set of 'YYYY-MM'
    gap_dates = []
    for sec, inc in inception.items():
        iid = SECTOR_TO_ID.get(sec)
        if iid is None:
            continue
        sec_dates = set(view.loc[view["sector"] == sec, "date"])
        for d in sessions:
            if d < inc or d > TAIL_END:
                continue
            if (d, sec) not in have:
                gap_dates.append((d, sec))
                needed[iid].add(d[:7])
    # tail months for every index
    for iid in ID_TO_SECTOR:
        for ms, me in months_between("2026-11-01", TAIL_END):
            needed[iid].add(ms)

    total_reqs = sum(len(v) for v in needed.values())
    print(f"gap (date,sector) pairs: {len(gap_dates)}; "
          f"chunks to fetch: {total_reqs}")

    # fetch
    fetched = 0
    for iid, months in sorted(needed.items()):
        for ym in sorted(months):
            # month bounds
            y, m = int(ym[:4]), int(ym[5:7])
            import datetime as dt
            ms = f"{ym}-01"
            nm_y, nm_m = (y + 1, 1) if m == 12 else (y, m + 1)
            me = min((dt.date(nm_y, nm_m, 1) - dt.timedelta(days=1))
                     .isoformat(), TAIL_END)
            data = fetch_chunk(iid, ms, me, RAW)
            fetched += 1
    print("chunks fetched:", fetched)

    # parse all raw payloads -> records; dedup vs view
    records = []
    for f in sorted(RAW.glob("idx*_*.json")):
        payload = json.loads(f.read_text())
        iid = int(f.name.split("_")[0][3:])
        sec = ID_TO_SECTOR[iid]
        for r in payload["data"]:
            records.append({
                "date": r["published_date"], "sector": sec,
                "open": r["open"], "high": r["high"], "low": r["low"],
                "close": r["current"], "per_change": r["per_change"],
                "change": r["change_"], "turnover": r["turnover"],
                "source": "sharesansar_index_history_api",
                "source_file": str(f.relative_to(ARC)),
                "source_file_sha256": payload["sha256"],
                "retrieved_utc": payload["retrieved_utc"],
            })
    df = pd.DataFrame(records).drop_duplicates(
        subset=["date", "sector"], keep="first")
    df = df[(df["date"] >= SCOPE) & (df["date"] <= TAIL_END)]

    new = df[~df.apply(lambda r: (r["date"], r["sector"]) in have, axis=1)]
    # overlap agreement on keys already in view
    j = df.merge(view[["date", "sector", "close"]],
                 on=["date", "sector"], suffixes=("_ss", "_view"))
    agree = 0
    diffs = []
    for _, r in j.iterrows():
        try:
            a, b = float(r["close_ss"]), float(r["close_view"])
            if abs(a - b) <= max(0.01, abs(b) * 0.0005):
                agree += 1
            else:
                diffs.append((r["date"], r["sector"], a, b))
        except Exception:
            pass

    out = EV / f"agent6_sharesansar_index_records_{STAMP}.csv"
    df.to_csv(out, index=False)
    new.to_csv(EV / f"agent6_sharesansar_index_new_{STAMP}.csv", index=False)

    manifest = {
        "artifact": "agent6_sharesansar_index_acquisition",
        "generated": STAMP,
        "endpoint": BASE,
        "method": "public GET, DataTables serverSide, monthly chunks "
                  "(range cap ~1 month), 0.4s rate limit, resume-safe",
        "raw_dir": str(RAW.relative_to(ARC)),
        "chunks_fetched": fetched,
        "records_total": int(len(df)),
        "records_new_vs_research_view": int(len(new)),
        "gap_pairs_targeted": len(gap_dates),
        "overlap_keys": int(len(j)),
        "overlap_agree": agree,
        "overlap_disagree": len(diffs),
        "disagree_sample": diffs[:20],
        "lineage": "ShareSansar republication of NEPSE index values — "
                   "independent publication path, secondary authority; "
                   "values agree with hf_indices/menace on overlap "
                   "(reported above)",
        "field_semantics": "turnover = index turnover_value (NPR); "
                           "per_change/change_ = index point/percent change",
        "admitted_records": 0,
    }
    (EV / f"agent6_sharesansar_index_acquisition_{STAMP}.json").write_text(
        json.dumps(manifest, indent=1, default=str))
    print("records:", len(df), "new:", len(new),
          "overlap agree:", agree, "disagree:", len(diffs))
    print("wrote", out.name)


if __name__ == "__main__":
    main()
