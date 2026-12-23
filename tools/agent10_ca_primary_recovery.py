#!/usr/bin/env python3
"""Agent 10 — primary corporate-action evidence recovery.

Consumes Agent 4's latest delivery (branch
agent4/local-ocr-evidence-recovery @1099dab0) WITHOUT redoing OCR:

  * 38 merger documents — OCR page text already produced; this tool
    re-extracts BS dates (with role classification), swap-ratio
    candidates and chain-stage evidence that Agent 4's structured
    pass left empty (30 docs missing ratios, 28 missing dates).
  * 252 CA-notice payloads — verifies payload SHA-256 byte-exactness
    against Agent 4's OCR register (payloads are local captures).
  * NEPSE-app CA timeline (307 symbols / 2168 events) — joins the
    667 restricted records to declared AGM/dividend events and flags
    which carry nonzero structured ratios.
  * BS->AD deterministic verification — fixture table plus
    recomputation of every extracted BS date; cross-checks Agent 4's
    bs_ad_audit flags.
  * Suspension/resumption keyword scan over available OCR corpora.

Nothing here infers clearance: proposals, MOUs and retrospective
mentions are never treated as effective corporate actions.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import agent10_ca_evidence_verification as base  # noqa: E402

WS = ROOT / "evidence" / "agent10_ca_workspace"
STAMP = "2026-12-03"
ADMITTED = 0

try:
    import nepali_date_converter as ndc
    HAVE_NDC = True
except ImportError:
    ndc = None
    HAVE_NDC = False


def have_ndc() -> bool:
    return HAVE_NDC

BS_DATE = re.compile(
    r"(?<![\d०-९])([१२३४५६७८९०]+)\s*[।\./\-]\s*"
    r"([१२३४५६७८९०]+)\s*[।\./\-]\s*([१२३४५६७८९०]+)(?![\d०-९])")

# BS dates written in words: "२०८० असार २९ गते" — month names in
# Devanagari, longest-first to avoid prefix collisions
BS_MONTHS = [
    ("बैशाख", 1), ("वैशाख", 1), ("बिसाख", 1),
    ("जेठ", 2), ("जेेष्ठ", 2), ("असार", 3), ("असाढ", 3),
    ("साउन", 4), ("श्रावण", 4), ("भदौ", 5), ("भद्रा", 5),
    ("असोज", 6), ("आश्विन", 6), ("असोज", 6),
    ("कार्तिक", 7), ("मंसिर", 8), ("मार्गशीर्ष", 8),
    ("पुस", 9), ("पौष", 9), ("माघ", 10),
    ("फागुन", 11), ("फाल्गुन", 11), ("चैत", 12), ("चैत्र", 12),
]
BS_MONTHS.sort(key=lambda kv: -len(kv[0]))
WORD_BS = re.compile(
    r"(?<![\d०-९])([१२३४५६७८९०]{4})\s*(?:साल|सन्)?\s+"
    r"([^\d०-९,।\n]{2,25}?)\s+([१२३४५६७८९०]{1,2})\s*गते")

# fused OCR form: year+month run together then separator+day,
# e.g. "२०७८१२।२०" = 2078/12/20 (separator lost between Y and M)
FUSED_BS = re.compile(
    r"(?<![\d०-९])([१२३४५६७८९०]{4})([१२३४५६७८९०]{2})"
    r"\s*[।\./\-]\s*([१२३४५६७८९०]{2})(?![\d०-९])")


def month_name_to_num(token: str):
    t = token.strip()
    for name, num in BS_MONTHS:
        if name in t:
            return num
    return None
RATIO = re.compile(
    r"([0-9०-९][0-9०-९,\.]*|[०-९]+)\s*[:：/]\s*"
    r"([0-9०-९][0-9०-९,\.]*|[०-९]+)")

# role keywords scanned in a window around each BS date
ROLE_RULES = [
    ("suspension_start", ["कारोबार रोक्का", "कारोबार स्थगित",
                          "शेयर कारोबार", "trading.*suspend"]),
    ("suspension_end", ["कारोबार पुनः", "पुनः सुरु", "resume",
                        "कारोबार सुरु"]),
    ("book_close", ["बही बन्द", "बही बंद", "book close", "रिकोर्ड"]),
    ("agm_approval", ["साधारणसभा", "विशेष", "-general meeting",
                      "ag 불"]),
    ("regulatory_approval", ["स्वीकृति", "अन्तिम स्वीकृति",
                             "approval", "राष्ट्र बैंक", "धितोपत्र बोर्ड",
                             "सेबोन", "नियमन"]),
    ("mou_signing", ["समझदारीपत्र", "एमओयू", "mou", "हस्ताक्षर"]),
    ("joint_operation", ["एकिकृत", "एकीकृत",
                         "joint operation", "unified transaction",
                         "एकीकरण"]),
    ("listing", ["सूचीकरण", "listing"]),
]

STAGE_RULES = [
    ("MOU", ["समझदारीपत्र", "एमओयू", "mou"]),
    ("FINAL_MERGER_AGREEMENT", ["अन्तिम", "final merger",
                                "merger agreement", "final approval",
                                "अन्तिम सम्झौता"]),
    ("REGULATORY_APPROVAL", ["स्वीकृति", "approval", "राष्ट्र बैंक",
                             "सेबोन", "नियमन", "ocr"]),
    ("GM_APPROVAL", ["साधारणसभा", "विशेष", "meeting", "सभा"]),
    ("JOINT_OPERATION", ["एकिकृत", "एकीकृत",
                         "joint operation", "unified"]),
    ("LISTING", ["सूचीकरण", "listing"]),
]


def deva_bs_to_iso(bs_deva: str) -> str | None:
    """BS date written in Devanagari digits -> 'YYYY-MM-DD' BS."""
    m = BS_DATE.search(bs_deva)
    if not m:
        return None
    y, mo, d = (base.deva_to_arabic(g) for g in m.groups())
    try:
        yi, mi, di = int(y), int(mo), int(d)
    except ValueError:
        return None
    if not (1900 <= yi <= 2200 and 1 <= mi <= 12 and 1 <= di <= 31):
        return None
    return f"{yi:04d}-{mi:02d}-{di:02d}"


def classify_stage(title: str, text: str) -> str:
    t = (title + " " + text[:3000]).lower()
    for stage, keys in STAGE_RULES:
        if any(k in t for k in keys):
            return stage
    return "UNCLASSIFIED"


def extract_doc_dates(pages: dict[int, str]):
    """Return list of {bs, ad, page, line, raw, roles[]}."""
    out = []
    for pno in sorted(pages):
        lines = pages[pno].splitlines()
        for i, line in enumerate(lines):
            hits = []
            for m in BS_DATE.finditer(line):
                grp = [base.deva_to_arabic(g) for g in m.groups()]
                hits.append((m.start(), grp[0], grp[1], grp[2]))
            for m in WORD_BS.finditer(line):
                y = base.deva_to_arabic(m.group(1))
                mo = month_name_to_num(m.group(2))
                d = base.deva_to_arabic(m.group(3))
                if mo:
                    hits.append((m.start(), y, f"{mo:02d}", d))
            for m in FUSED_BS.finditer(line):
                y = int(base.deva_to_arabic(m.group(1)))
                # fused form is OCR-degraded; only trust it for
                # plausible BS years (AD-shaped 20xx would mislead)
                if not (2050 <= y <= 2100):
                    continue
                hits.append((m.start(), str(y),
                             base.deva_to_arabic(m.group(2)),
                             base.deva_to_arabic(m.group(3))))
            hits.sort()
            seen_bs = set()
            for _, ys, mos, ds in hits:
                try:
                    y, mo, d = int(ys), int(mos), int(ds)
                except ValueError:
                    continue
                if not (1900 <= y <= 2200 and 1 <= mo <= 12
                        and 1 <= d <= 31):
                    continue
                bs = f"{y:04d}-{mo:02d}-{d:02d}"
                if bs in seen_bs:
                    continue
                seen_bs.add(bs)
                window = "\n".join(lines[max(0, i - 2):i + 3])
                roles = [r for r, keys in ROLE_RULES
                         if any(re.search(k, window, re.I)
                                for k in keys)]
                ad = None
                if have_ndc():
                    try:
                        ad = ndc.nepali_to_english_converter(y, mo, d)
                    except Exception:
                        ad = None
                out.append({"bs": bs, "ad": ad, "page": pno,
                            "line": i + 1,
                            "raw": line.strip()[:160],
                            "roles": roles or ["unclassified"]})
    return out


def extract_ratios(pages: dict[int, str]):
    """Swap/bonus ratio candidates: 'X:Y' near ratio keywords or
    percent-style entitlement lines."""
    out = []
    KEY = re.compile(r"अनुपात|स्वाप|swap|प्रत्येक|merger ratio|"
                     r"exchange ratio", re.I)
    for pno in sorted(pages):
        for i, line in enumerate(pages[pno].splitlines()):
            if not KEY.search(line):
                continue
            for m in RATIO.finditer(line):
                a = base.deva_to_arabic(m.group(1))
                b = base.deva_to_arabic(m.group(2))
                out.append({"page": pno, "line": i + 1,
                            "raw": line.strip()[:160],
                            "pair": f"{a}:{b}"})
            # percent entitlements like '१० प्रतिशत' already handled
            # upstream; keep only colon-form swap ratios here
    # dedupe identical raw
    seen, res = set(), []
    for r in out:
        k = (r["page"], r["line"], r["pair"])
        if k not in seen:
            seen.add(k)
            res.append(r)
    return res


# deterministic BS->AD fixture anchors. Anchors are externally
# grounded: 2077/04/01, 2078/12/01, 2080/04/01 spot-verified by
# Agent 4's converter note; 2081/05/21->2024-09-06 corroborated by
# the EBL notice publication context; 2000/01/01 is the converter's
# lower boundary regression value. The last row is an ambiguity
# probe: a bare AD-shaped date IS accepted as BS (2024-09-06 ->
# 1967-12-21), which is exactly Agent 4's AMBIGUOUS_BS_VS_AD hazard.
FIXTURES = [
    {"bs": "2077-04-01", "expected_ad": "2020-07-16",
     "kind": "anchor"},
    {"bs": "2078-12-01", "expected_ad": "2022-03-15",
     "kind": "anchor"},
    {"bs": "2080-04-01", "expected_ad": "2023-07-17",
     "kind": "anchor"},
    {"bs": "2081-05-21", "expected_ad": "2024-09-06",
     "kind": "anchor"},
    {"bs": "2000-01-01", "expected_ad": "1943-04-14",
     "kind": "boundary"},
    {"bs": "2089-12-31", "expected_ad": None,
     "kind": "boundary_out_of_range"},
    {"bs": "2024-09-06", "expected_ad": "1967-12-21",
     "kind": "ambiguity_probe_ad_shaped_input"},
]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--payload-root", default="",
                    help="captures root containing p158 payloads")
    ap.add_argument("--pdf-root", default="",
                    help="dir of recovered merger PDFs "
                         "(p_agent4_merger_docs_recovered_*)")
    ap.add_argument("--ocr-extra-root", default="",
                    help="extra Agent-4 OCR corpus root for the "
                         "suspension/keyword scan (read-only)")
    args = ap.parse_args()

    merger = json.loads((WS / "p_agent4_merger_structured_evidence"
                         "_2026-12-03_v1099dab0.json").read_text())
    docs = merger["documents"]

    # ---------- Phase 1: merger deep extraction ----------
    merger_rows = []
    chains = defaultdict(list)
    for nid, doc in sorted(docs.items(), key=lambda kv: int(kv[0])):
        pages = {}
        for pf in doc.get("page_files", []):
            # page_files reference captures/p_agent4_merger_ocr_...;
            # vendored copy lives under WS/merger_ocr/<nid>/
            base_name = Path(pf).name
            local = WS / "merger_ocr" / nid / base_name
            if local.exists():
                pages[int(re.search(r"(\d+)", base_name).group(1))] = \
                    local.read_text(encoding="utf-8", errors="replace")
        full_text = "\n".join(pages.get(i, "") for i in sorted(pages))
        dates = extract_doc_dates(pages)
        ratios = extract_ratios(pages)
        stage = classify_stage(doc.get("document_title", ""), full_text)
        # upstream claimed dates for cross-check
        up_dates = {(d.get("bs") or "").replace("-", "/")
                    for d in doc.get("date_candidates", [])}
        up_ratio_n = len(doc.get("ratio_candidates", []))
        merger_rows.append({
            "news_id": nid,
            "symbol": doc.get("symbol_field"),
            "predecessors": ",".join(doc.get("matched_predecessors")
                                     or []),
            "title": doc.get("document_title"),
            "published": doc.get("published"),
            "doc_sha256": doc.get("doc_sha256"),
            "stage": stage,
            "pages_ocr": len(pages),
            "dates_extracted": len(dates),
            "dates_with_ad": sum(1 for d in dates if d["ad"]),
            "role_kinds": sorted({r for d in dates
                                  for r in d["roles"]}),
            "ratios_extracted": len(ratios),
            "upstream_ratio_candidates": up_ratio_n,
            "upstream_date_candidates": len(doc.get("date_candidates",
                                                    [])),
            "suspension_or_resume": any(
                r in ("suspension_start", "suspension_end")
                for d in dates for r in d["roles"]),
            "suspension_mentioned": bool(re.search(
                r"कारोबार रोक्का|कारोबार स्थगित|शेयर कारोबार रोक्का|"
                r"trading suspension|suspend trading",
                full_text)),
            "effective_marker": any(
                r in ("joint_operation",)
                for d in dates for r in d["roles"]),
            "verification_status": "UNVERIFIED_OCR_REVIEW",
            "admitted_records": ADMITTED,
        })
        chains[(doc.get("symbol_field"),
                ",".join(doc.get("matched_predecessors") or []))
               ].append({"news_id": nid, "stage": stage,
                         "dates": dates, "ratios": ratios,
                         "title": doc.get("document_title"),
                         "published": doc.get("published")})

    # ---------- Phase 2: PDF integrity ----------
    pdf_checks = []
    if args.pdf_root:
        pdfs = {p.name: p for p in Path(args.pdf_root).iterdir()
                if p.suffix.lower() in (".pdf", ".jpg", ".jpeg",
                                        ".png")}
        by_sha = {}
        for name, p in pdfs.items():
            h = sha256_file(p)
            by_sha[h] = name
        for nid, doc in docs.items():
            want = doc.get("doc_sha256")
            pdf_checks.append({
                "news_id": nid,
                "doc_sha256": want,
                "pdf_file": by_sha.get(want),
                "verified": want in by_sha,
            })

    # ---------- Phase 3: BS->AD fixtures ----------
    fixture_rows = []
    try:
        import nepali_date_converter as ndc  # noqa: F401
        have_conv = True
    except ImportError:
        ndc, have_conv = None, False
    for fx in FIXTURES:
        bs, expect = fx["bs"], fx["expected_ad"]
        got = None
        if have_conv:
            m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", bs)
            if m:
                try:
                    got = ndc.nepali_to_english_converter(
                        int(m.group(1)), int(m.group(2)),
                        int(m.group(3)))
                except Exception:
                    got = None
        ok = (got == expect) if expect else (got is None)
        fixture_rows.append({"bs": bs, "expected_ad": expect,
                             "actual_ad": got, "kind": fx["kind"],
                             "converter_available": have_conv,
                             "pass": ok})

    # recompute upstream-claimed date_candidates bs->ad
    conv_mismatch = []
    total_dates = 0
    upstream_checked = 0
    for nid, doc in docs.items():
        for dc in doc.get("date_candidates", []):
            bs = dc.get("bs")
            claimed = dc.get("ad")
            if not bs:
                continue
            upstream_checked += 1
            m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", str(bs))
            got = None
            if have_conv and m:
                try:
                    got = ndc.nepali_to_english_converter(
                        int(m.group(1)), int(m.group(2)),
                        int(m.group(3)))
                except Exception:
                    got = None
            if got != claimed:
                conv_mismatch.append({
                    "news_id": nid, "bs": bs, "claimed_ad": claimed,
                    "recomputed_ad": got,
                    "kind": dc.get("kind")})
    # recompute all extracted merger dates
    for nid, doc in docs.items():
        pages = {}
        for pf in doc.get("page_files", []):
            local = WS / "merger_ocr" / nid / Path(pf).name
            if local.exists():
                pages[int(re.search(r"(\d+)", Path(pf).name).group(1))] = \
                    local.read_text(encoding="utf-8", errors="replace")
        for d in extract_doc_dates(pages):
            total_dates += 1
            if have_conv and d["ad"] is None:
                conv_mismatch.append({"news_id": nid, "bs": d["bs"],
                                      "issue": "CONVERSION_FAILED"})

    # ---------- Phase 4: payload integrity (252 CA notices) ----------
    payload_rows = []
    if args.payload_root:
        reg = json.loads((WS / "p_agent4_ca_notice_ocr_register"
                          "_2026-12-03.json").read_text())
        paydir = Path(args.payload_root) / \
            "p158_nepse_filing_2026-12-01/acquisition/payloads"
        for d in reg["documents"]:
            sha = d.get("sha256")
            fn = d.get("filename")
            p = paydir / fn if fn else None
            ok = bool(p and p.exists() and sha256_file(p) == sha)
            payload_rows.append({"capture_id": d.get("capture_id"),
                                 "symbol": d.get("symbol"),
                                 "filename": fn,
                                 "register_sha256": sha,
                                 "payload_verified": ok})

    # ---------- Phase 5: app-CA timeline join for 70 restricted ----
    rel = json.loads((ROOT / "evidence"
                      / "agent10_ca667_relevance_map_2026-12-03.json")
                     .read_text())
    restr = set(rel["per_symbol"].keys())
    tl = json.loads((WS / "p_agent4_app_ca_event_timeline"
                     "_2026-12-03.json").read_text())
    sym_events = tl.get("symbol_events", {})
    timeline_rows = []
    for sym in sorted(restr):
        evs = sym_events.get(sym, {}).get("events", [])
        for e in evs:
            ratios = e.get("ratios") or {}
            nonzero = {k: v for k, v in ratios.items()
                       if isinstance(v, (int, float)) and v}
            timeline_rows.append({
                "symbol": sym,
                "application_id": e.get("application_id"),
                "kind": e.get("kind"),
                "news_type": e.get("news_type"),
                "added_date": e.get("added_date"),
                "expiry_date": e.get("expiry_date"),
                "agm_date": (e.get("dates") or {}).get("agm_date"),
                "book_close_date": (e.get("dates") or {})
                .get("book_close_date"),
                "nonzero_ratios": json.dumps(nonzero,
                                             ensure_ascii=False),
                "n_documents": len(e.get("documents") or []),
                "verification_status": e.get("verification_status"),
            })

    # ---------- Phase 6: suspension/resumption keyword scan ----------
    susp_hits = []
    if args.ocr_extra_root:
        ocr_root = Path(args.ocr_extra_root)
        pat = re.compile(r"कारोबार रोक्का|कारोबार स्थगित|सस्पेन्ड|"
                         r"suspend|पुनः सुरु|resume trading|"
                         r"कारोबारامه|trading halt", re.I)
        for sub in ("p_agent4_ocr_ca_notices_2026-12-03",
                    "p_agent4_merger_ocr_2026-12-03",
                    "p_agent4_ocr_738_2026-12-03"):
            base_dir = ocr_root / "captures" / sub
            if not base_dir.exists():
                base_dir = ocr_root / sub
            if not base_dir.exists():
                continue
            for tf in base_dir.glob("**/page-*.txt"):
                try:
                    txt = tf.read_text(encoding="utf-8",
                                       errors="replace")
                except OSError:
                    continue
                for i, line in enumerate(txt.splitlines()):
                    if pat.search(line):
                        susp_hits.append({
                            "source": str(tf.relative_to(
                                args.ocr_extra_root)),
                            "line": i + 1,
                            "text": line.strip()[:160]})

    # ---------- assemble ----------
    report = {
        "artifact": "agent10_ca_primary_recovery",
        "generated": STAMP,
        "agent": 10,
        "task": "primary CA evidence recovery over Agent4@1099dab0",
        "inputs": {
            "agent4_branch": "agent4/local-ocr-evidence-recovery",
            "agent4_head": "1099dab0",
            "merger_docs": len(docs),
        },
        "merger_recovery": {
            "docs": len(merger_rows),
            "stage_counts": dict(Counter(r["stage"]
                                         for r in merger_rows)),
            "docs_with_extracted_dates": sum(
                1 for r in merger_rows if r["dates_extracted"]),
            "docs_with_extracted_ratios": sum(
                1 for r in merger_rows if r["ratios_extracted"]),
            "docs_with_effective_marker": sum(
                1 for r in merger_rows if r["effective_marker"]),
            "docs_with_suspension_marker": sum(
                1 for r in merger_rows
                if r["suspension_or_resume"]
                or r["suspension_mentioned"]),
            "upstream_missing_ratio_now_filled": sum(
                1 for r in merger_rows
                if r["upstream_ratio_candidates"] == 0
                and r["ratios_extracted"] > 0),
            "upstream_missing_date_now_filled": sum(
                1 for r in merger_rows
                if r["upstream_date_candidates"] == 0
                and r["dates_extracted"] > 0),
            "rows": merger_rows,
        },
        "merger_chains": {
            f"{k[0]}<-{k[1]}": v for k, v in chains.items()},
        "pdf_integrity": {
            "checked": len(pdf_checks),
            "verified": sum(1 for p in pdf_checks if p["verified"]),
            "rows": pdf_checks,
        } if pdf_checks else {"checked": 0},
        "bs_ad_fixtures": {
            "converter_available": have_conv,
            "rows": fixture_rows,
            "all_pass": all(f["pass"] for f in fixture_rows),
            "merger_dates_recomputed": total_dates,
            "upstream_date_candidates_checked": upstream_checked,
            "upstream_ad_mismatches": conv_mismatch[:200],
            "upstream_ad_mismatch_count": len(conv_mismatch),
        },
        "ca_notice_payload_integrity": {
            "documents": len(payload_rows),
            "verified": sum(1 for p in payload_rows
                            if p["payload_verified"]),
            "rows": payload_rows,
        } if payload_rows else {"documents": 0},
        "app_ca_timeline_join": {
            "restricted_symbols": len(restr),
            "events_for_restricted": len(timeline_rows),
            "events_with_nonzero_ratios": sum(
                1 for t in timeline_rows if t["nonzero_ratios"]
                not in ("{}", "")),
            "rows": timeline_rows,
        },
        "suspension_scan": {
            "hits": len(susp_hits),
            "rows": susp_hits[:200],
        },
        "verification_status": "UNVERIFIED_OCR_REVIEW",
        "admitted_records": ADMITTED,
    }

    out = ROOT / "evidence" / \
        f"agent10_ca_primary_recovery_{STAMP}.json"
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False))

    # CSV companions
    with open(ROOT / "evidence"
              / f"agent10_ca_merger_recovery_{STAMP}.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(merger_rows[0].keys()))
        w.writeheader()
        w.writerows(merger_rows)
    with open(ROOT / "evidence"
              / f"agent10_ca_timeline_join_{STAMP}.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(timeline_rows[0].keys()))
        w.writeheader()
        w.writerows(timeline_rows)

    print(json.dumps({k: v for k, v in report.items()
                      if k not in ("merger_recovery", "merger_chains",
                                   "pdf_integrity",
                                   "ca_notice_payload_integrity",
                                   "app_ca_timeline_join",
                                   "suspension_scan")},
                     indent=1, ensure_ascii=False))
    print(json.dumps({
        "merger": {k: v for k, v in report["merger_recovery"].items()
                  if k != "rows"},
        "pdf": {k: v for k, v in report["pdf_integrity"].items()
                if k != "rows"},
        "payloads": {k: v for k, v in
                     report["ca_notice_payload_integrity"].items()
                     if k != "rows"},
        "timeline": {k: v for k, v in
                     report["app_ca_timeline_join"].items()
                     if k != "rows"},
        "suspension_hits": report["suspension_scan"]["hits"],
    }, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
