#!/usr/bin/env python3
"""Agent-4 OCR-recovery T02: batch OCR of re-acquired merger documents.

Pipeline per document (resumable — skips pages with existing .txt):
  PDF  -> pdfimages -j (embedded scans) ; fallback pdftoppm -png -r 200
  JPG  -> direct
  -> tesseract -l nep+eng --psm 4 -> per-page .txt + .tsv confidence

Outputs under evidence/captures/p_agent4_merger_ocr_2026-12-03/:
  <newsid>/page-NNN.txt, page-NNN.tsv
Index JSON records doc sha256, page count, per-page char counts, mean
confidence, and work-image sha256. OCR output is UNVERIFIED research text —
never admitted evidence. admitted_records=0.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAP = ROOT / "evidence" / "captures" / "p_agent4_merger_docs_recovered_2026-12-03"
OUTDIR = ROOT / "evidence" / "captures" / "p_agent4_merger_ocr_2026-12-03"
INDEX = ROOT / "evidence" / "p_agent4_merger_ocr_index_2026-12-03.json"
BIN = "/tmp/ocrroot2/bin"
ENV = dict(os.environ,
           DYLD_LIBRARY_PATH="/tmp/ocrroot2/lib",
           TESSDATA_PREFIX="/tmp/ocrroot2/share/tessdata")
WORK = Path("/private/tmp/merger_ocr_work")
DPI = "200"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, env=ENV,
                          timeout=600, **kw)


def ocr_image(img: Path, stem: Path):
    """Single tesseract TSV pass; reconstruct .txt lines + collect conf."""
    tsv_path = Path(str(stem) + ".tsv")
    txt_path = stem.with_suffix(".txt")
    if txt_path.exists() and tsv_path.exists():
        return True
    run([f"{BIN}/tesseract", str(img), str(stem), "-l", "nep+eng",
         "--psm", "4", "tsv"])
    if not tsv_path.exists():
        return False
    # rebuild plain text grouped by (block,par,line)
    lines = {}
    confs = []
    for row in tsv_path.read_text(errors="replace").splitlines()[1:]:
        p = row.split("\t")
        if len(p) < 12 or p[0] != "5":
            continue
        try:
            confs.append(float(p[10]))
        except ValueError:
            pass
        key = (p[2], p[3], p[4])
        lines.setdefault(key, []).append((int(p[6]), p[11]))
    out = []
    for key in sorted(lines, key=lambda k: tuple(int(x) for x in k)):
        words = [w for _, w in sorted(lines[key])]
        out.append(" ".join(words))
    txt_path.write_text("\n".join(out) + ("\n" if out else ""))
    if confs:
        stem.with_suffix(".conf").write_text(
            f"{sum(confs)/len(confs):.3f}\n")
    # keep bulky TSV in the local work dir; index records its sha256
    work_tsv = WORK / stem.parent.name / (stem.name + ".tsv")
    work_tsv.parent.mkdir(parents=True, exist_ok=True)
    tsv_sha = sha(tsv_path)
    tsv_path.rename(work_tsv)
    stem.with_suffix(".tsvsha").write_text(tsv_sha + "\n")
    return True


def page_images(doc: Path, newsid: str):
    """Return list of (page_no, image_path) using embedded scans or render."""
    work = WORK / newsid
    work.mkdir(parents=True, exist_ok=True)
    imgs = []
    if doc.suffix == ".pdf":
        npages = None
        pi = run([f"{BIN}/pdfinfo", str(doc)])
        for line in pi.stdout.splitlines():
            if line.startswith("Pages:"):
                try:
                    npages = int(line.split()[1])
                except (ValueError, IndexError):
                    pass
        # embedded scans only map 1:1 to pages when counts match exactly
        r = run([f"{BIN}/pdfimages", "-list", str(doc)])
        nimgs = sum(1 for l in r.stdout.splitlines()
                    if l.strip() and l.split()[0].isdigit())
        if npages and nimgs == npages:
            run([f"{BIN}/pdfimages", "-j", str(doc), str(work / "emb")])
            files = sorted(work.glob("emb-*.jpg")) + sorted(work.glob("emb-*.jpeg"))
            for i, f in enumerate(files, 1):
                imgs.append((i, f))
            if imgs:
                return imgs
        # fallback: render all pages (correct page refs, includes text layer)
        run([f"{BIN}/pdftoppm", "-png", "-r", DPI, str(doc),
             str(work / "pg")])
        files = sorted(work.glob("pg-*.png"))
        for i, f in enumerate(files, 1):
            imgs.append((i, f))
        return imgs
    else:
        return [(1, doc)]


def main():
    docs = sorted(CAP.glob("*.pdf")) + sorted(CAP.glob("*.jpg"))
    OUTDIR.mkdir(parents=True, exist_ok=True)
    index = []
    for doc in docs:
        newsid = doc.name.split("_")[0]
        od = OUTDIR / newsid
        od.mkdir(exist_ok=True)
        rec = {"news_id": int(newsid), "doc_file": doc.name,
               "doc_sha256": sha(doc), "doc_bytes": doc.stat().st_size,
               "ocr": {"engine": "tesseract 5.3.4", "langs": "nep+eng",
                       "psm": 4, "dpi": DPI,
                       "tessdata": "tessdata_best"},
               "pages": []}
        try:
            pages = page_images(doc, newsid)
        except Exception as e:
            rec["error"] = f"render: {e}"[:200]
            index.append(rec)
            continue
        for pno, img in pages:
            stem = od / f"page-{pno:03d}"
            ok = ocr_image(img, stem)
            prec = {"page": pno, "image_sha256": sha(img),
                    "image_file": str(img)}
            tsvsha = Path(str(stem) + ".tsvsha")
            if not tsvsha.exists():
                tsvsha = stem.with_suffix(".tsvsha")
            if tsvsha.exists():
                prec["tsv_sha256"] = tsvsha.read_text().strip()
            txt = stem.with_suffix(".txt")
            if ok and txt.exists():
                t = txt.read_text(errors="replace")
                prec["chars"] = len(t.strip())
                prec["text_file"] = str(txt.relative_to(ROOT))
                conf_f = Path(str(stem) + ".conf")
                if not conf_f.exists():
                    conf_f = stem.with_suffix(".conf")
                if conf_f.exists():
                    try:
                        prec["mean_conf"] = float(conf_f.read_text().strip())
                    except ValueError:
                        pass
            else:
                prec["error"] = "ocr_failed"
            rec["pages"].append(prec)
        index.append(rec)
        print(newsid, len(rec["pages"]), "pages", flush=True)
    INDEX.write_text(json.dumps({
        "artifact": "p_agent4_merger_ocr_index",
        "generated": "2026-12-03", "agent": 4,
        "purpose": "T02 OCR recovery of re-acquired merger PDFs; text is UNVERIFIED research output, not admitted evidence",
        "admitted_records": 0,
        "documents": index,
    }, indent=1))
    print("DONE", len(index))


if __name__ == "__main__":
    sys.exit(main())
