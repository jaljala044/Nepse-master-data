#!/usr/bin/env python3
"""Agent-4 T10: effective-dated trading suspension/resumption ledger.

Aggregates every suspension/resumption/integrated-operation date
candidate from:
  - 738-doc OCR CA candidates (p_agent4_ocr_ca_candidates)
  - CA-notice OCR candidates (p_agent4_ocr_ca_extract over ca_notices
    output, when present)
  - merger structured evidence date_candidates

Each ledger entry binds security identity, event kind, BS/AD date,
source document sha256, page/line and verification status.
Intervals are derived ONLY where both endpoints are evidenced;
undocumented periods are recorded as UNKNOWN — never assumed
suspension-free. Integrated-operation dates are kept distinct from
trading resumption.

Emits evidence/p_agent4_suspension_resumption_ledger_2026-12-03.json
admitted_records=0.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CA_CAND = ROOT / "evidence" / "p_agent4_ocr_ca_candidates_2026-12-03.json"
MERGER = ROOT / "evidence" / "p_agent4_merger_structured_evidence_2026-12-03.json"
CAIDX = ROOT / "evidence" / "p_agent4_ocr_ca_notices_index_2026-12-03.json"
CAOCR = ROOT / "evidence" / "captures" / "p_agent4_ocr_ca_notices_2026-12-03"
OUT = ROOT / "evidence" / "p_agent4_suspension_resumption_ledger_2026-12-03.json"

SUS_KINDS = {"trading_suspension", "trading_resumption",
             "integrated_operation"}

# trading context required — financial statements also suspend loan
# interest recognition, directors, and projects; those are NOT trading
# suspensions
TRADING_CTX = re.compile(
    r"शेयर|कारोबार|धितोपत्र|trading|market|नेप्से|nepse|sena", re.I)


def trading_context(text: str) -> bool:
    return bool(TRADING_CTX.search(text))

DEV = str.maketrans("०१२३४५६७८९", "0123456789")
BS_DATE = re.compile(
    r"(२०\d{2})[।\.,/\s]+(\d{1,2})[।\.,/\s]+(\d{1,2})")


def norm_date(raw: str):
    t = raw.translate(DEV)
    m = re.match(r"(\d{4})\D+(\d{1,2})\D+(\d{1,2})", t)
    if not m:
        return None
    return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


def ca_notice_events():
    """Scan OCR'd CA-notice page texts for suspension/resumption lines."""
    events = []
    if not CAIDX.exists():
        return events
    idx = json.loads(CAIDX.read_text())
    reg = {d["capture_id"]: d for d in json.loads(
        (ROOT / "evidence" / "p_agent4_ca_notice_ocr_register_2026-12-03.json")
        .read_text())["documents"]}
    for cid, v in idx["documents"].items():
        if v.get("status") != "done":
            continue
        od = CAOCR / cid
        sym = reg.get(cid, {}).get("symbol")
        for txt in sorted(od.glob("page-*.txt")):
            pno = int(txt.stem.split("-")[1])
            for i, line in enumerate(
                    txt.read_text(errors="replace").splitlines()):
                t = line.strip()
                if len(t) < 6:
                    continue
                low = t.lower()
                kind = None
                if re.search(r"रोक्का|निलम्बन|suspend", t, re.I):
                    kind = "trading_suspension"
                elif re.search(r"पुनः.{0,15}(कारोबार|व्यापार|प्रारम्भ)|resum",
                               t, re.I):
                    kind = "trading_resumption"
                elif re.search(r"एकीकृत|संयुक्त.{0,20}(कारोबार|व्यवसाय)|"
                               r"joint.?operat", t, re.I):
                    kind = "integrated_operation"
                if not kind:
                    continue
                dates = [norm_date(m.group(0)) for m in BS_DATE.finditer(t)]
                dates = [d for d in dates if d]
                events.append({
                    "security": sym, "kind": kind,
                    "dates_on_line": dates,
                    "announcement_date": None,
                    "suspension_start": None,
                    "resumption_date": None,
                    "integrated_operation_date": None,
                    "unknown_interval": True,
                    "capture_id": cid,
                    "document_sha256": v.get("payload_sha256"),
                    "page": pno, "line": i + 1,
                    "raw_text": t[:250],
                    "trading_context": trading_context(t),
                    "verification_status": "UNVERIFIED_OCR_REVIEW",
                })
    return events


def main():
    entries = []
    if CA_CAND.exists():
        for c in json.loads(CA_CAND.read_text())["candidates"]:
            for k in c["kinds"]:
                if k in SUS_KINDS:
                    line_dates = [norm_date(m.group(0))
                                  for m in BS_DATE.finditer(c["raw_text"])]
                    line_dates = [d for d in line_dates if d]
                    entries.append({
                        "security": c.get("symbol"), "kind": k,
                        "dates_on_line": line_dates,
                        "announcement_date": None,
                        "suspension_start": None,
                        "resumption_date": None,
                        "integrated_operation_date": None,
                        "unknown_interval": True,
                        "capture_id": c["capture_id"],
                        "document_sha256": c.get("payload_sha256"),
                        "page": c["page"], "line": c["line"],
                        "raw_text": c["raw_text"],
                        "page_mean_conf": c.get("page_mean_conf"),
                        "trading_context": trading_context(c["raw_text"]),
                        "verification_status": "UNVERIFIED_OCR_REVIEW",
                        "source": "738_ocr_candidates"})
    if MERGER.exists():
        for nid, doc in json.loads(MERGER.read_text())["documents"].items():
            for dt in doc.get("date_candidates", []):
                if dt["kind"] in SUS_KINDS:
                    entries.append({
                        "security": doc.get("symbol_field"),
                        "kind": dt["kind"],
                        "dates_on_line": [dt.get("ad")] if dt.get("ad") else [],
                        "announcement_date": None,
                        "suspension_start": (dt.get("ad") if dt["kind"] ==
                                             "trading_suspension" else None),
                        "resumption_date": (dt.get("ad") if dt["kind"] ==
                                            "trading_resumption" else None),
                        "integrated_operation_date": (
                            dt.get("ad") if dt["kind"] ==
                            "integrated_operation" else None),
                        "unknown_interval": dt["kind"] == "trading_suspension",
                        "capture_id": f"merger-{nid}",
                        "document_sha256": doc.get("doc_sha256"),
                        "page": dt["page"], "line": dt["line"],
                        "raw_text": dt["raw_text"],
                        "bs_date": dt.get("bs"), "ad_date": dt.get("ad"),
                        "trading_context": trading_context(dt["raw_text"]),
                        "verification_status": "UNVERIFIED_OCR_REVIEW",
                        "source": "merger_structured"})
    entries += ca_notice_events()

    # per-security rollup: dated vs undated events
    by_sec = {}
    for e in entries:
        by_sec.setdefault(e.get("security") or "UNKNOWN", []).append(e)
    ledger = {s: {"events": evs,
                  "n_events": len(evs),
                  "n_trading_context": sum(
                      1 for e in evs if e.get("trading_context")),
                  "qualified_events": [e for e in evs
                                       if e.get("trading_context")],
                  "n_dated": sum(1 for e in evs
                                 if any([e.get("suspension_start"),
                                         e.get("resumption_date"),
                                         e.get("integrated_operation_date")]
                                        + e.get("dates_on_line", []))),
                  "status": "UNVERIFIED_LEDGER_CANDIDATE"}
              for s, evs in sorted(by_sec.items())}

    out = {
        "artifact": "p_agent4_suspension_resumption_ledger",
        "generated": "2026-12-03", "agent": 4,
        "task": "T10 effective-dated suspension/resumption ledger",
        "semantics": "Integrated-operation dates are NOT trading "
                     "resumption. Undocumented intervals are UNKNOWN, "
                     "never assumed suspension-free. Announcement vs "
                     "start vs resumption kept distinct.",
        "agent1_overlap": "P350 11,743 records / 1,107 CA_WINDOW_CONFLICT "
                          "— see p_agent4_p350_conflict_overlap artifact; "
                          "22 conflict symbols have held OCR'd notices",
        "total_entries": len(entries),
        "securities": len(ledger),
        "ledger": ledger,
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("entries", len(entries), "securities", len(ledger))


if __name__ == "__main__":
    main()
