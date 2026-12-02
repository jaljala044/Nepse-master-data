"""Agent-4 T02 — resumable corporate-action text extraction over the
2,780 P158 official NEPSE filing PDFs.

For every capture in the payload-accessibility manifest: verify SHA-256,
extract text via pypdf, scan for corporate-action terminology, and record
a per-document disposition + candidate event snippets to a JSONL
checkpoint. Resumable: already-recorded capture_ids are skipped.

This is EXTRACTION ONLY — keyword hits are candidates, not verified
events. No admission, no lifecycle changes.
"""
import argparse
import hashlib
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "evidence/p158_payload_accessibility_manifest_2026-12-01.json"
ACQ_DEFAULT = Path("/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/"
                   "evidence/captures/p158_nepse_filing_2026-12-01/acquisition")
OUT_DEFAULT = ROOT / "evidence/p_agent4_ca_pdf_extraction.jsonl"
SUMMARY_DEFAULT = ROOT / "evidence/p_agent4_ca_pdf_extraction_summary.json"

MAX_PAGES = 80
MAX_CHARS = 400_000

# Corporate-action terminology (English filings; romanized variants too).
TERMS = {
    "bonus": r"\bbonus\b|बोनस|बोनश",
    "rights": r"\bright[s]?\s+(issue|sharing|offer)|rights\s+issue|अधिकार",
    "dividend": r"\bdividend\b|लाभांश|benefit",
    "split": r"\b(stock\s+)?split\b|share\s+split|स्तर(?=विभाजन)|विभाजन",
    "merger": r"\bmerg|amalgamat|acquisition|takeover|merger",
    "book_closure": r"book[\s_-]?clos|record\s+date|अभिलेख",
    "agm": r"\bagm\b|annual\s+general\s+meeting",
    "bonus_ratio": r"\b\d+(\.\d+)?\s*%\s*bonus|bonus\s+(of|issue|shares?)|bonus\s+ratio",
    "dividend_pct": r"\b\d+(\.\d+)?\s*%\s*(cash\s+)?dividend|dividend\s+of\s+\d",
    "face_value": r"face\s+value|par\s+value|अंकित\s+मूल्य",
}
TERM_RES = {k: re.compile(v, re.I) for k, v in TERMS.items()}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def process_one(job):
    """job = (capture dict, acquisition_dir). Returns checkpoint record."""
    cap, acq = job
    rec = {"capture_id": cap["capture_id"], "sha256": cap["sha256"],
           "symbol": cap.get("symbol"), "endpoint": cap.get("endpoint"),
           "reference_id": cap.get("reference_id"),
           "processed_at": datetime.now(timezone.utc).isoformat()}
    path = Path(acq) / cap["raw_path"]
    try:
        if not path.exists():
            rec.update(status="missing_payload", error=str(path))
            return rec
        digest = _sha256(path)
        if digest != cap["sha256"]:
            rec.update(status="hash_mismatch", error=digest)
            return rec
        from pypdf import PdfReader
        import io
        reader = PdfReader(io.BytesIO(path.read_bytes()))
        n_pages = len(reader.pages)
        text_parts = []
        total = 0
        for i, page in enumerate(reader.pages[:MAX_PAGES]):
            try:
                t = page.extract_text() or ""
            except Exception:
                t = ""
            text_parts.append(t)
            total += len(t)
            if total >= MAX_CHARS:
                break
        text = "\n".join(text_parts)
        rec["pages"] = n_pages
        rec["pages_read"] = min(n_pages, MAX_PAGES)
        rec["chars"] = len(text)
        if not text.strip():
            rec["status"] = "no_text_layer"
            return rec
        hits = {}
        snippets = []
        low = text.lower()
        for name, rx in TERM_RES.items():
            ms = list(rx.finditer(text))
            if ms:
                hits[name] = len(ms)
                for m in ms[:3]:
                    s = max(0, m.start() - 120)
                    e = min(len(text), m.end() + 160)
                    snippets.append({"term": name,
                                     "snippet": re.sub(r"\s+", " ", text[s:e])[:300]})
        rec["status"] = "ok"
        rec["keyword_hits"] = hits
        rec["snippets"] = snippets[:12]
        rec["candidate_ca"] = bool(hits.get("bonus") or hits.get("rights")
                                   or hits.get("dividend") or hits.get("split")
                                   or hits.get("merger"))
        return rec
    except Exception as e:  # noqa: BLE001
        rec.update(status="error", error=f"{type(e).__name__}: {e}")
        return rec


def load_done(out_path: Path):
    done = set()
    if out_path.exists():
        for line in out_path.read_text().splitlines():
            try:
                done.add(json.loads(line)["capture_id"])
            except Exception:
                pass
    return done


def cmd_run(args):
    man = json.loads(Path(args.manifest).read_text())
    caps = man["captures"]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = load_done(out)
    todo = [c for c in caps if c["capture_id"] not in done]
    if args.limit:
        todo = todo[: args.limit]
    print(f"total={len(caps)} done={len(done)} todo={len(todo)}", flush=True)
    jobs = [(c, args.acquisition_dir) for c in todo]
    n = 0
    with out.open("a") as fh, ProcessPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(process_one, j) for j in jobs]
        for fut in as_completed(futs):
            rec = fut.result()
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            n += 1
            if n % 100 == 0:
                print(f"processed {n}/{len(jobs)}", flush=True)
    # summary over the whole checkpoint file
    statuses = {}
    cand = 0
    for line in out.read_text().splitlines():
        try:
            r = json.loads(line)
        except Exception:
            continue
        statuses[r["status"]] = statuses.get(r["status"], 0) + 1
        cand += 1 if r.get("candidate_ca") else 0
    summary = {"artifact": "p_agent4_ca_pdf_extraction_summary",
               "generated_at": datetime.now(timezone.utc).isoformat(),
               "total_captures": len(caps), "dispositions": statuses,
               "candidate_ca_docs": cand, "admitted_records": 0}
    Path(args.summary).write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", default=str(MANIFEST))
    ap.add_argument("--acquisition-dir", default=str(ACQ_DEFAULT))
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    ap.add_argument("--summary", default=str(SUMMARY_DEFAULT))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    cmd_run(args)


if __name__ == "__main__":
    sys.exit(main())
