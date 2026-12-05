#!/usr/bin/env python3
"""Agent-4 CA04 follow-up: context-based resolution of AMBIGUOUS_BS_VS_AD
and INVALID_BS_DATE rows from p_agent4_bs_ad_audit.

For each flagged date, locate the raw string inside the source
artifact and inspect +-120 chars of context for era markers:
  BS:  वि.सं., B.S., Bikram, सम्वत, sambat, or Devanagari digits
      (१०५० style years >= 1900 BS are unambiguous anyway)
  AD:  A.D., AD, ISO date adjacency, English month names

Resolution classes:
  CONTEXT_BS / CONTEXT_AD  — marker found near the date
  CONTEXT_NONE             — no marker; stays unresolved
  STILL_AMBIGUOUS          — conflicting markers

Emits evidence/p_agent4_date_context_resolution_2026-12-03.json
admitted_records=0.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
AUDIT = EV / "p_agent4_bs_ad_audit_2026-12-03.json"
OUT = EV / "p_agent4_date_context_resolution_2026-12-03.json"

BS_MARK = re.compile(
    r"वि\.?\s*सं\.?|B\.?\s*S\.?|Bikram|सम्वत|sambat|samvat", re.I)
AD_MARK = re.compile(
    r"\bA\.?\s*D\.?\b|\bAD\b|Anno Domini", re.I)
MONTH_EN = re.compile(
    r"January|February|March|April|May|June|July|August|September|"
    r"October|November|December", re.I)


def find_contexts(obj, needle, out, path=""):
    """Collect (path, string) pairs containing needle date text."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            find_contexts(v, needle, out, f"{path}/{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            find_contexts(v, needle, out, f"{path}[{i}]")
    elif isinstance(obj, str) and needle in obj:
        out.append((path, obj))


def variants(y, m, d):
    """Candidate raw renderings of the flagged date."""
    dev = str.maketrans("0123456789", "०१२३४५६७८९")
    y_, m_, d_ = str(y), f"{m:02d}", f"{d:02d}"
    ydev, mdev, ddev = (y_.translate(dev), m_.translate(dev),
                        d_.translate(dev))
    return {
        f"{y_}-{m_}-{d_}", f"{y_}/{m_}/{d_}", f"{y_}.{m_}.{d_}",
        f"{ydev}-{mdev}-{ddev}", f"{ydev}/{mdev}/{ddev}",
        f"{ydev}.{mdev}.{ddev}",
        f"{y_}-{m}-{d}", f"{ydev}-{mdev}-{ddev}".replace("००", "०"),
    }


def classify_context(text):
    bs = bool(BS_MARK.search(text))
    ad = bool(AD_MARK.search(text))
    en_month = bool(MONTH_EN.search(text))
    if bs and not ad:
        return "CONTEXT_BS"
    if ad or en_month:
        if bs:
            return "STILL_AMBIGUOUS"
        return "CONTEXT_AD"
    return "CONTEXT_NONE"


def main():
    audit = json.loads(AUDIT.read_text())
    flagged = [r for r in audit["conversions"]
               if r["flag"] in ("AMBIGUOUS_BS_VS_AD", "INVALID_BS_DATE",
                                "OUT_OF_EXPECTED_RANGE")]
    src_cache = {}

    def load(src):
        if src not in src_cache:
            src_cache[src] = json.loads((EV / src).read_text())
        return src_cache[src]

    results = []
    counts = {}
    for row in flagged:
        y, m, d = (int(x) for x in row["bs"].split("-"))
        needles = variants(y, m, d)
        verdicts = set()
        evidence = []
        for src in row["sources"]:
            try:
                data = load(src)
            except Exception:
                continue
            for nd in needles:
                hits = []
                find_contexts(data, nd, hits)
                for path, text in hits[:5]:
                    i = text.find(nd)
                    tail = text[i + len(nd):i + len(nd) + 16]
                    ctx = text[max(0, i - 120):i + len(nd) + 120]
                    v = classify_context(ctx)
                    # ISO-8601 datetime tail (YYYY-MM-DDTHH:MM...) is
                    # unambiguously AD regardless of era markers
                    if re.match(r"T\d{2}:\d{2}", tail) or \
                            re.match(r"\d{2}:\d{2}", tail):
                        v = "CONTEXT_AD"
                    verdicts.add(v)
                    evidence.append({"source": src, "path": path,
                                     "context": ctx[:300]})
        if "CONTEXT_BS" in verdicts and "CONTEXT_AD" not in verdicts \
                and "STILL_AMBIGUOUS" not in verdicts:
            final = "RESOLVED_CONTEXT_BS"
        elif verdicts & {"CONTEXT_AD"} and "CONTEXT_BS" not in verdicts \
                and "STILL_AMBIGUOUS" not in verdicts:
            final = "RESOLVED_CONTEXT_AD"
        elif "STILL_AMBIGUOUS" in verdicts:
            final = "STILL_AMBIGUOUS"
        else:
            final = "UNRESOLVED_NO_CONTEXT"
        counts[final] = counts.get(final, 0) + 1
        results.append({"bs": row["bs"], "ad_if_bs": row["ad"],
                        "sources": row["sources"],
                        "audit_flag": row["flag"],
                        "resolution": final,
                        "context_verdicts": sorted(verdicts),
                        "evidence": evidence[:3]})

    out = {
        "artifact": "p_agent4_date_context_resolution",
        "generated": "2026-12-03", "agent": 4,
        "task": "CA04 context resolution of ambiguous/invalid dates",
        "flagged_input": len(flagged),
        "resolution_counts": counts,
        "results": results,
        "semantics": "Context markers are heuristic — RESOLVED_* still "
                     "requires Agent 10 page-image confirmation for "
                     "digit-level OCR conflicts.",
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False))
    print(json.dumps(counts, indent=1), "of", len(flagged))


if __name__ == "__main__":
    main()
