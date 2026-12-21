#!/usr/bin/env python3
"""Agent-4 CA02: exact event matching for the 667 restricted P355
records — replicate Agent 1's +/-10d stage-date window on the
normalized NEPSE-app filings and emit the triggering events with
effective-date detail.

Window semantics (from agent1 tools/p355_ca_conflict_resolution.py
@ FETCH_HEAD): stage_dates keys book_close_date / agm_date /
added_date / expiry_date; hit if |stage_date - record_date| <= 10d;
NONZERO if any cashDividend/bonusShare/rightShare > 0 across
dividends_notice / book_close_notice / agm_notice.

For every triggering event we add: parsed book-close ISO (structured
field preferred, body parse flagged), distribution amounts, ISIN,
filing window, document filePaths for PDF verification, and the
relation record_date vs book_close_date (BEFORE/AFTER/SAME/UNKNOWN).

This is evidence for adjudication — it does NOT clear conflicts.
Emits evidence/p_agent4_p355_triggering_events_2026-12-03.json
admitted_records=0.
"""
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from p_agent4_app_ca_conflict_join import (  # noqa: E402
    BODY_DATE, FY_RE, parse_body_date)

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
RECS = EV / "p_agent4_nepse_app_ca_records_2026-12-02.jsonl"
P355 = Path("/private/tmp/p355.json")
OUT = EV / "p_agent4_p355_triggering_events_2026-12-03.json"
WINDOW = 10


def d10(s):
    s = (s or "")[:10]
    return s if len(s) == 10 and s[4] == "-" else None


def amounts(e):
    tot = {}
    for k in ("dividends_notice", "book_close_notice", "agm_notice"):
        n = e.get(k) or {}
        if isinstance(n, dict):
            for f in ("cashDividend", "bonusShare", "rightShare"):
                try:
                    v = float(n.get(f) or 0)
                except (TypeError, ValueError):
                    v = 0.0
                if v:
                    tot[f"{k}.{f}"] = v
    return tot


def norm_event(r):
    """Minimal stage_dates + amounts view matching Agent 1 semantics."""
    body = r.get("news_body") or ""
    sd = {"added_date": d10(r.get("added_date")),
          "expiry_date": d10(r.get("expiry_date"))}
    an = r.get("agm_notice") or {}
    if isinstance(an, dict):
        if an.get("bookCloseDate"):
            sd["book_close_date"] = d10(str(an["bookCloseDate"]))
        if an.get("agmDate"):
            sd["agm_date"] = d10(str(an["agmDate"]))
    # body fallback for missing structured dates
    for label, a, b, y in BODY_DATE.findall(body):
        key = label.strip().lower().replace(" ", "_")
        if key in sd and sd[key]:
            continue
        parsed = parse_body_date(a, b, y)
        iso = parsed.get("iso")
        if iso:
            sd[key] = iso
    return {
        "application_id": r.get("application_id"),
        "kind": r.get("kind"),
        "symbol": r.get("symbol"),
        "fiscal_year": None,
        "stage_dates": sd,
        "amounts": amounts(r),
        "isin": (r.get("security") or {}).get("isin"),
        "face_value": (r.get("security") or {}).get("face_value"),
        "source_sha256": r.get("source_sha256"),
        "added_date": r.get("added_date"),
        "expiry_date": r.get("expiry_date"),
        "documents": [{"filePath": d.get("filePath"),
                       "encryptedId": d.get("encryptedId")}
                      for d in (r.get("documents") or [])],
        "verification_status": "DECLARED_UNATTESTED",
    }


def relation(rec_date, book_close):
    if not rec_date or not book_close:
        return "UNKNOWN"
    d0, d1 = date.fromisoformat(rec_date), date.fromisoformat(book_close)
    if d1 < d0:
        return "BOOK_CLOSE_BEFORE_RECORD"
    if d1 == d0:
        return "BOOK_CLOSE_SAME_DAY"
    return "BOOK_CLOSE_AFTER_RECORD"


def main():
    events = []
    fy = FY_RE
    for line in RECS.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        e = norm_event(r)
        m = fy.search(r.get("news_body") or "")
        if m:
            e["fiscal_year"] = f"{m.group(1)}-{m.group(2)}"
        events.append(e)
    by_sym = defaultdict(list)
    for e in events:
        if e["symbol"]:
            by_sym[e["symbol"]].append(e)

    p355 = json.loads(P355.read_text())
    restricted = [r for r in p355["records"]
                  if not r.get("factually_eligible_after")]

    out_records = []
    cls_counts = Counter()
    for r in restricted:
        d0 = date.fromisoformat(r["date"])
        hits = []
        for e in by_sym.get(r["symbol"], []):
            for k in ("book_close_date", "agm_date", "added_date",
                      "expiry_date"):
                v = e["stage_dates"].get(k)
                if not v:
                    continue
                try:
                    dd = date.fromisoformat(v)
                except ValueError:
                    continue
                if abs((dd - d0).days) <= WINDOW:
                    hits.append({"stage_key": k, "stage_date": v,
                                 "event": e})
        nonzero = any(sum(h["event"]["amounts"].values()) > 0
                      for h in hits)
        # dedupe events, keep all stage hits
        seen = {}
        for h in hits:
            seen.setdefault(h["event"]["application_id"],
                            {"event": h["event"], "stage_hits": []})
            seen[h["event"]["application_id"]]["stage_hits"].append(
                {"stage_key": h["stage_key"],
                 "stage_date": h["stage_date"]})
        trig = []
        for appid, pack in seen.items():
            e = pack["event"]
            bc = e["stage_dates"].get("book_close_date")
            trig.append({
                "application_id": appid, "kind": e["kind"],
                "fiscal_year": e["fiscal_year"],
                "stage_dates": e["stage_dates"],
                "amounts": e["amounts"],
                "stage_hits_in_window": pack["stage_hits"],
                "isin": e["isin"],
                "record_vs_book_close": relation(r["date"], bc),
                "documents": e["documents"],
                "source_sha256": e["source_sha256"],
                "verification_status": "DECLARED_UNATTESTED",
            })
        klass = ("NONZERO_DISTRIBUTION_EVENT_IN_WINDOW" if nonzero
                 else "ZERO_OR_NO_AMOUNT_EVENTS_IN_WINDOW"
                 if hits else "NO_TRIGGERING_EVENT_FOUND")
        cls_counts[klass] += 1
        # record-level rollup for adjudication
        nonzero_amts = [t["amounts"] for t in trig
                        if sum(t["amounts"].values()) > 0]
        rels = Counter(t["record_vs_book_close"] for t in trig)
        out_records.append({
            "date": r["date"], "symbol": r["symbol"],
            "security_id": r.get("security_id"),
            "p355_resolution_class": r.get("resolution_class"),
            "triggering_stage_keys": sorted(
                {h["stage_key"] for h in hits}),
            "match_class": klass,
            "rollup": {
                "n_events": len(trig),
                "n_nonzero_events": len(nonzero_amts),
                "nonzero_amounts": nonzero_amts,
                "book_close_relations": dict(rels),
                "earliest_book_close": min(
                    (t["stage_dates"].get("book_close_date")
                     for t in trig if t["stage_dates"].get(
                         "book_close_date")), default=None),
                "latest_book_close": max(
                    (t["stage_dates"].get("book_close_date")
                     for t in trig if t["stage_dates"].get(
                         "book_close_date")), default=None),
            },
            "triggering_events": trig,
        })

    out = {
        "artifact": "p_agent4_p355_triggering_events",
        "generated": "2026-12-03", "agent": 4,
        "task": "CA02 exact event matching for 667 restricted records",
        "window_days": WINDOW,
        "window_semantics_source": "agent1 tools/"
            "p355_ca_conflict_resolution.py @ FETCH_HEAD",
        "restricted_records": len(restricted),
        "match_class_counts": dict(cls_counts),
        "records": out_records,
        "semantics": "Triggering events are DECLARED_UNATTESTED app "
                     "filings within +/-10d of the record date. "
                     "record_vs_book_close is a factual relation, not a "
                     "clearance verdict — Agent 1/10 adjudicate whether "
                     "the observation predates the ex-basis.",
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False))
    print(json.dumps(dict(cls_counts), indent=1), "of", len(restricted))


if __name__ == "__main__":
    main()
