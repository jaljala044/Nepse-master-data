#!/usr/bin/env python3
"""Agent-4 OCR-recovery T03: resumable local OCR batch for scanned financial
documents (the 738 no-text-layer P158 captures, prioritizing annual reports).

Per document:
  - verify local payload sha256 against the review register (binding)
  - extract embedded scans (pdfimages -j) when image count == page count,
    else render pages with pdftoppm -r <dpi>
  - OCR each page: tesseract 5.3.4 -l nep+eng --psm 4 (tsv -> txt+conf)
  - checkpoint per page; index JSON rewritten after every document

Outputs (committed):
  evidence/captures/p_agent4_ocr_738_2026-12-03/<capture_id>/page-NNN.txt
  evidence/captures/p_agent4_ocr_738_2026-12-03/<capture_id>/page-NNN.conf
  evidence/captures/p_agent4_ocr_738_2026-12-03/<capture_id>/page-NNN.tsvsha
  evidence/p_agent4_ocr_738_index_2026-12-03.json

Page renders + TSVs stay in /private/tmp/ocr738_work (local only; sha256
recorded in the index). Originals are never modified.
OCR text is UNVERIFIED research output — not admitted evidence.
admitted_records=0.
"""
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT.parent
REG = ROOT / "evidence" / "p_agent4_no_text_layer_review_register_2026-12-02.json"
OUTDIR = ROOT / "evidence" / "captures" / "p_agent4_ocr_738_2026-12-03"
INDEX = ROOT / "evidence" / "p_agent4_ocr_738_index_2026-12-03.json"
BIN = "/tmp/ocrroot2/bin"
ENV = dict(os.environ,
           DYLD_LIBRARY_PATH="/tmp/ocrroot2/lib",
           TESSDATA_PREFIX="/tmp/ocrroot2/share/tessdata")
WORK = Path("/private/tmp/ocr738_work")
DPI = "200"
CLASS_ORDER = ["annual_report", "audited_financial_statement",
               "quarterly_statement", "corporate_action", "agm", "other"]


def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha_file(p: Path) -> str:
    return sha_bytes(p.read_bytes())


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, env=ENV,
                          timeout=900)


def ocr_page(img: Path, stem: Path):
    tsv_path = Path(str(stem) + ".tsv")
    txt_path = stem.with_suffix(".txt")
    if txt_path.exists():
        return True
    run([f"{BIN}/tesseract", str(img), str(stem), "-l", "nep+eng",
         "--psm", "4", "tsv"])
    if not tsv_path.exists():
        return False
    lines, confs = {}, []
    for row in tsv_path.read_text(errors="replace").splitlines()[1:]:
        p = row.split("\t")
        if len(p) < 12 or p[0] != "5":
            continue
        try:
            confs.append(float(p[10]))
        except ValueError:
            pass
        lines.setdefault((p[2], p[3], p[4]), []).append((int(p[6]), p[11]))
    out = []
    for key in sorted(lines, key=lambda k: tuple(int(x) for x in k)):
        out.append(" ".join(w for _, w in sorted(lines[key])))
    txt_path.write_text("\n".join(out) + ("\n" if out else ""))
    if confs:
        stem.with_suffix(".conf").write_text(f"{sum(confs)/len(confs):.3f}\n")
    work_tsv = WORK / stem.parent.name / (stem.name + ".tsv")
    work_tsv.parent.mkdir(parents=True, exist_ok=True)
    tsv_sha = sha_file(tsv_path)
    tsv_path.rename(work_tsv)
    stem.with_suffix(".tsvsha").write_text(tsv_sha + "\n")
    return True


def page_images(pdf: Path, work: Path):
    imgs = []
    pi = run([f"{BIN}/pdfinfo", str(pdf)])
    npages = None
    for line in pi.stdout.splitlines():
        if line.startswith("Pages:"):
            try:
                npages = int(line.split()[1])
            except (ValueError, IndexError):
                pass
    if npages is None:
        return []
    il = run([f"{BIN}/pdfimages", "-list", str(pdf)])
    nimgs = sum(1 for l in il.stdout.splitlines()
                if l.strip() and l.split()[0].isdigit())
    if nimgs == npages:
        run([f"{BIN}/pdfimages", "-j", str(pdf), str(work / "emb")])
        files = sorted(work.glob("emb-*.jpg")) + sorted(work.glob("emb-*.jpeg"))
        if len(files) == npages:
            return [(i, f) for i, f in enumerate(files, 1)]
    run([f"{BIN}/pdftoppm", "-png", "-r", DPI, str(pdf), str(work / "pg")])
    files = sorted(work.glob("pg-*.png"))
    return [(i, f) for i, f in enumerate(files, 1)]


def load_index():
    if INDEX.exists():
        return json.loads(INDEX.read_text())
    return {"artifact": "p_agent4_ocr_738_index",
            "generated": "2026-12-03", "agent": 4,
            "purpose": "Resumable OCR of no-text-layer financial captures; UNVERIFIED research text",
            "admitted_records": 0, "documents": {}}


def main():
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])
    only_class = None
    if "--class" in sys.argv:
        only_class = sys.argv[sys.argv.index("--class") + 1]
    shard = None
    if "--shard" in sys.argv:
        shard = sys.argv[sys.argv.index("--shard") + 1]  # "i/n"
    reg = json.loads(REG.read_text())
    docs = reg["documents"]
    docs.sort(key=lambda d: (CLASS_ORDER.index(d["document_class"])
                             if d["document_class"] in CLASS_ORDER else 99,
                             d.get("symbol") or "", d.get("capture_id") or ""))
    if only_class:
        docs = [d for d in docs if d["document_class"] == only_class]
    if shard:
        i, n_shards = (int(x) for x in shard.split("/"))
        docs = [d for j, d in enumerate(docs) if j % n_shards == i]
    idx = load_index()
    idx["documents"] = idx.get("documents", {})
    done_ids = {k for k, v in idx["documents"].items()
                if v.get("status") == "done"}
    n = 0
    for doc in docs:
        cid = doc["capture_id"]
        if cid in done_ids:
            continue
        if limit is not None and n >= limit:
            break
        rec = {"symbol": doc.get("symbol"),
               "document_class": doc.get("document_class"),
               "source_url": doc.get("source_url"),
               "register_sha256": doc.get("sha256"),
               "pages_expected": doc.get("pages"),
               "started_at": datetime.now(timezone.utc).isoformat()}
        lp = doc.get("local_path")
        payload = BASE / lp if lp else None
        try:
            if not payload or not payload.exists():
                rec["status"] = "missing_payload"
            else:
                actual = sha_file(payload)
                rec["payload_sha256"] = actual
                if actual != doc.get("sha256"):
                    rec["status"] = "sha_mismatch"
                else:
                    work = WORK / cid
                    work.mkdir(parents=True, exist_ok=True)
                    imgs = page_images(payload, work)
                    od = OUTDIR / cid
                    od.mkdir(parents=True, exist_ok=True)
                    precs = []
                    for pno, img in imgs:
                        stem = od / f"page-{pno:03d}"
                        ok = ocr_page(img, stem)
                        pr = {"page": pno, "image_sha256": sha_file(img)}
                        cf = Path(str(stem) + ".conf")
                        if not cf.exists():
                            cf = stem.with_suffix(".conf")
                        if cf.exists():
                            try:
                                pr["mean_conf"] = float(cf.read_text().strip())
                            except ValueError:
                                pass
                        tx = stem.with_suffix(".txt")
                        if tx.exists():
                            pr["chars"] = len(tx.read_text(errors="replace").strip())
                            pr["text_file"] = str(tx.relative_to(ROOT))
                        if not ok:
                            pr["error"] = "ocr_failed"
                        precs.append(pr)
                    rec["pages"] = precs
                    rec["status"] = "done"
                    rec["finished_at"] = datetime.now(timezone.utc).isoformat()
        except Exception as e:  # noqa: BLE001
            rec["status"] = "error"
            rec["error"] = f"{type(e).__name__}: {e}"[:200]
        # merge-on-write: reload disk index so concurrent shards don't
        # clobber each other's checkpoints
        if INDEX.exists():
            try:
                disk = json.loads(INDEX.read_text())
                disk_docs = disk.get("documents", {})
                for k, v in disk_docs.items():
                    if k != cid:
                        idx["documents"].setdefault(k, v)
            except Exception:
                pass
        idx["documents"][cid] = rec
        INDEX.write_text(json.dumps(idx))
        n += 1
        print(cid, doc.get("symbol"), doc.get("document_class"),
              rec["status"], flush=True)
    print("DONE batch", n)


if __name__ == "__main__":
    main()
