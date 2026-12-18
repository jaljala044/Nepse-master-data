#!/usr/bin/env python3
"""Agent-4: P355 CA_WINDOW_CONFLICT resolution evidence for Agent 1.

For each of Agent 1's 667 still-restricted P355 records whose symbol has
held OCR'd CA notices, extract candidate corporate-action events
(declaration date, book closure, effective/ex date, entitlement ratio)
from the OCR'd notice text and bind them to the conflicting record.

Output is EVIDENCE FOR ADJUDICATION — not clearance. A candidate event
with a verified effective date outside the observation window may let
Agent 1 downgrade the conflict; nothing here self-resolves.

Emits evidence/p_agent4_p355_resolution_evidence_2026-12-03.json
admitted_records=0.
"""
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
P355 = Path("/private/tmp/p355.json")
LEDGER = ROOT / "evidence" / "p_agent4_ca_evidence_ledger_2026-12-03.json"
CAREGR = ROOT / "evidence" / "p_agent4_ca_notice_ocr_register_2026-12-03.json"
CAIDX = ROOT / "evidence" / "p_agent4_ocr_ca_notices_index_2026-12-03.json"
CAOCR = ROOT / "evidence" / "captures" / "p_agent4_ocr_ca_notices_2026-12-03"
OUT = ROOT / "evidence" / "p_agent4_p355_resolution_evidence_2026-12-03.json"

DEV = str.maketrans("०१२३४५६७८९", "0123456789")
BS_DATE = re.compile(r"(२०\d{2})[।\.,/\s]+(\d{1,2})[।\.,/\s]+(\d{1,2})")
AD_DATE = re.compile(r"\b(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\b")

EVENT_RX = re.compile(
    r"बोनस|bonus|नगद लाभांश|लाभांश|dividend|अधिकार|rights|अंश[ -]?विभाजन|"
    r"stock ?split|गाभ्ने|गाभिने|merger", re.I)
RATIO_RX = re.compile(
    r"\d[\d,।.]*\s*(?:प्रतिशत|%|प्रतिशत)?\s*(?:बोनस|bonus|लाभांश|dividend|"
    r"अधिकार|rights)|(?:बोनस|bonus|लाभांश|dividend|अधिकार|rights)[^\n]{0,40}"
    r"\d[\d,।.]*", re.I)

DATE_CTX = [
    ("book_closure", re.compile(r"कारीवार बन्द|शेयरधनी लगत|book.?clos|दाखिला खारेज", re.I)),
    ("ex_date", re.compile(r"एक्ज|ex[- ]?date|कार्यान्वयन|हस्तान्तरण मिति|सूची removable", re.I)),
    ("effective_date", re.compile(r"प्रभावकारी|लागू|कार्यान्वयन मिति|effective", re.I)),
    ("record_date", re.compile(r"रेकर्ड|record date|शेयरधनी.{0,15}मिति", re.I)),
    ("announcement", re.compile(r"घोषणा|सूचना|जानकारी|पत्र|प्रकाशित", re.I)),
]


def git_show(path, rev="FETCH_HEAD"):
    return subprocess.run(["git", "-C", str(ROOT), "show",
                           f"{rev}:{path}"], capture_output=True, text=True)


def classify(lines, idx):
    lo, hi = max(0, idx - 2), min(len(lines), idx + 3)
    w = "\n".join(lines[lo:hi])
    for k, rx in DATE_CTX:
        if rx.search(w):
            return k
    return "unclassified"


def norm_bs(y, m, d):
    y, m, d = int(y), int(m), int(d)
    return f"{y}-{m:02d}-{d:02d}"


def extract_events(cid, sym, sha):
    """Pull candidate CA events from one OCR'd notice."""
    od = CAOCR / cid
    events = []
    for txt in sorted(od.glob("page-*.txt")):
        pno = int(txt.stem.split("-")[1])
        lines = txt.read_text(errors="replace").splitlines()
        for i, t in enumerate(lines):
            t = t.strip()
            if len(t) < 8 or not EVENT_RX.search(t):
                continue
            kinds = []
            for k, pat in (("bonus_issue", r"बोनस|bonus"),
                           ("dividend", r"लाभांश|dividend"),
                           ("rights_issue", r"अधिकार|rights"),
                           ("stock_split", r"अंश[ -]?विभाजन|stock ?split"),
                           ("merger_acquisition", r"गाभ्ने|गाभिने|merger")):
                if re.search(pat, t, re.I):
                    kinds.append(k)
            if not kinds:
                continue
            # dates/ratios typically sit on adjacent lines in the notice block
            block = lines[max(0, i - 6):min(len(lines), i + 7)]
            block_txt = "\n".join(block)
            dates = []
            seen = set()
            for j, bl in enumerate(block):
                gi = max(0, i - 6) + j
                for m in BS_DATE.finditer(bl):
                    key = ("bs", norm_bs(*[x.translate(DEV) for x in
                                          m.groups()]))
                    if key in seen:
                        continue
                    seen.add(key)
                    dates.append({"kind": classify(lines, gi),
                                  "bs": key[1],
                                  "raw": bl.strip()[:200]})
                for m in AD_DATE.finditer(bl):
                    ad = f"{m.group(1)}-{int(m.group(2)):02d}-" \
                         f"{int(m.group(3)):02d}"
                    key = ("ad", ad)
                    if key in seen:
                        continue
                    seen.add(key)
                    dates.append({"kind": classify(lines, gi),
                                  "ad": ad,
                                  "raw": bl.strip()[:200]})
            ratio = None
            rm = RATIO_RX.search(block_txt)
            if rm:
                ratio = rm.group(0)[:120]
            events.append({
                "capture_id": cid, "symbol": sym,
                "document_sha256": sha, "page": pno, "line": i + 1,
                "event_kinds": kinds, "dates": dates[:10],
                "ratio_candidate": ratio,
                "raw_text": t[:300],
                "verification_status": "UNVERIFIED_OCR_REVIEW",
            })
    return events


def main():
    p355 = json.loads(P355.read_text())
    restricted = [r for r in p355["records"]
                  if not r.get("factually_eligible_after")]

    reg = {d["capture_id"]: d for d in
           json.loads(CAREGR.read_text())["documents"]}
    cidx = json.loads(CAIDX.read_text())
    # symbol -> [(cid, sha)]
    sym_docs = defaultdict(list)
    for cid, d in reg.items():
        for ref in d.get("referenced_by", []):
            if cidx["documents"].get(cid, {}).get("status") == "done":
                sym_docs[ref[0]].append((cid, d["sha256"]))

    # extract events once per (symbol, doc)
    events_by_sym = defaultdict(list)
    for sym, docs in sym_docs.items():
        seen = set()
        for cid, sha in docs:
            if cid in seen:
                continue
            seen.add(cid)
            events_by_sym[sym].extend(extract_events(cid, sym, sha))

    resolutions = []
    covered = uncovered = 0
    for r in restricted:
        sym = r["symbol"]
        evs = events_by_sym.get(sym, [])
        if not evs:
            uncovered += 1
            resolutions.append({**{k: r.get(k) for k in
                                   ("date", "symbol", "security_id",
                                    "resolution_class",
                                    "triggering_stage_keys")},
                                "evidence_status": "BLOCKED_EXTERNAL",
                                "note": "no held OCR'd CA notice for symbol"})
            continue
        covered += 1
        resolutions.append({
            "date": r.get("date"), "symbol": sym,
            "security_id": r.get("security_id"),
            "resolution_class": r.get("resolution_class"),
            "triggering_stage_keys": r.get("triggering_stage_keys"),
            "evidence_status": "CANDIDATE_EVENTS_EXTRACTED",
            "candidate_events": evs[:40],
            "n_candidate_events": len(evs),
            "note": "dates/ratios are UNVERIFIED_OCR_REVIEW; Agent 1 must "
                    "adjudicate window overlap vs record date",
        })

    out = {
        "artifact": "p_agent4_p355_resolution_evidence",
        "generated": "2026-12-03", "agent": 4,
        "task": "resolve Agent 1 P355 remaining 667 CA restrictions",
        "p355_source": "agent1/p353-p360-final-data-certification "
                       "p355_ca_window_conflict_resolution_2026-12-03.json",
        "restricted_records": len(restricted),
        "records_with_candidate_evidence": covered,
        "records_blocked_external": uncovered,
        "resolution_classes": {
            "NONZERO_DISTRIBUTION_EVENT_IN_WINDOW": "candidate events "
                "extracted where notices held; effective-date "
                "verification still required",
            "ZERO_STRUCTURED_BODY_MENTIONS_UNCERTAIN": "same",
        },
        "resolutions": resolutions,
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("restricted", len(restricted), "covered", covered,
          "blocked", uncovered)


if __name__ == "__main__":
    main()
