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
  evidence/captures/p_agent4_ocr_738_2026-12-03/<capture_id>/page-NNN.{txt,conf,tsv,tsvsha}
  evidence/p_agent4_ocr_738_index_2026-12-03.json

Page renders stay in /private/tmp/ocr738_work (local only; image sha256
recorded per page in the index). TSVs are committed alongside txt/conf so
the sha256 in .tsvsha binds durable evidence. Originals are never modified.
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
DATE_TAG = "2026-12-03"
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


def derive_text_conf(tsv_path: Path):
    """Recompute (text, mean_conf) from a Tesseract TSV — the single
    source of truth for derived page artifacts."""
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
    text = "\n".join(out) + ("\n" if out else "")
    conf = sum(confs) / len(confs) if confs else None
    return text, conf


def page_artifacts_valid(stem: Path) -> bool:
    """Independent integrity check: all four artifacts must exist, the
    recorded TSV sha256 must match the committed TSV bytes, and the
    derived .txt/.conf must equal recomputation from that TSV — so a
    corrupted text or confidence file is detected even when the TSV
    hash is intact."""
    tsv_path = Path(str(stem) + ".tsv")
    txt_path = stem.with_suffix(".txt")
    conf_path = stem.with_suffix(".conf")
    sha_path = stem.with_suffix(".tsvsha")
    try:
        if sha_path.read_text().strip() != sha_file(tsv_path):
            return False
        text, conf = derive_text_conf(tsv_path)
        if txt_path.read_text(errors="replace") != text:
            return False
        if conf is None:
            return not conf_path.exists()
        return (conf_path.exists()
                and conf_path.read_text().strip() == f"{conf:.3f}")
    except (OSError, ValueError):
        return False


def ocr_page(img: Path, stem: Path):
    tsv_path = Path(str(stem) + ".tsv")
    txt_path = stem.with_suffix(".txt")
    conf_path = stem.with_suffix(".conf")
    sha_path = stem.with_suffix(".tsvsha")
    # resume safety: skip only when the full artifact set verifies —
    # TSV hash AND independently recomputed derived text/confidence
    if page_artifacts_valid(stem):
        return True
    run([f"{BIN}/tesseract", str(img), str(stem), "-l", "nep+eng",
         "--psm", "4", "tsv"])
    if not tsv_path.exists():
        return False
    text, conf = derive_text_conf(tsv_path)
    txt_path.write_text(text)
    if conf is not None:
        conf_path.write_text(f"{conf:.3f}\n")
    elif conf_path.exists():
        conf_path.unlink()
    sha_path.write_text(sha_file(tsv_path) + "\n")
    return True


def config_current(rec: dict, engine_sig: str) -> bool:
    """A completed record is current only if it was produced under the
    active OCR configuration fingerprint."""
    return rec.get("engine_sig", engine_sig) == engine_sig


def merge_checkpoint(idx: dict, cid: str, rec: dict, index_path: Path):
    """Merge-on-write checkpoint: reload the on-disk index so concurrent
    shard workers cannot clobber each other's records, then atomically
    replace the index file."""
    if index_path.exists():
        try:
            disk = json.loads(index_path.read_text())
            for k, v in disk.get("documents", {}).items():
                if k != cid:
                    idx["documents"].setdefault(k, v)
        except Exception:
            pass
    idx["documents"][cid] = rec
    tmp = index_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(idx))
    os.replace(tmp, index_path)


def page_images(pdf: Path, work: Path):
    # non-PDF payloads (single-image notice scans) -> one page
    head = pdf.open("rb").read(8)
    if head[:3] == b"\xff\xd8\xff" or head[:4] == b"\x89PNG":
        ext = "jpg" if head[:3] == b"\xff\xd8\xff" else "png"
        img = work / f"single.{ext}"
        img.write_bytes(pdf.read_bytes())
        return [(1, img)]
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


def engine_versions():
    tess = run([f"{BIN}/tesseract", "--version"]).stdout.splitlines()
    pop = run([f"{BIN}/pdftoppm", "-v"]).stderr.splitlines()
    td = "/tmp/ocrroot2/share/tessdata"
    trained = {}
    for lang in ("nep", "eng", "hin"):
        p = Path(td) / f"{lang}.traineddata"
        if p.exists():
            trained[lang] = sha_file(p)
    script = Path(__file__).resolve()
    return {"tesseract": tess[0] if tess else "unknown",
            "poppler": pop[0] if pop else "unknown",
            "traineddata_sha256": trained,
            "dpi": DPI, "psm": "4", "langs": "nep+eng",
            "script_sha256": sha_file(script)}


def main():
    global REG, OUTDIR, INDEX
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])
    only_class = None
    if "--class" in sys.argv:
        only_class = sys.argv[sys.argv.index("--class") + 1]
    shard = None
    if "--shard" in sys.argv:
        shard = sys.argv[sys.argv.index("--shard") + 1]  # "i/n"
    if "--register" in sys.argv:
        REG = Path(sys.argv[sys.argv.index("--register") + 1])
    if "--tag" in sys.argv:
        tag = sys.argv[sys.argv.index("--tag") + 1]
        OUTDIR = ROOT / "evidence" / "captures" / f"p_agent4_ocr_{tag}_{DATE_TAG}"
        INDEX = ROOT / "evidence" / f"p_agent4_ocr_{tag}_index_{DATE_TAG}.json"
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
    idx["engine"] = engine_versions()
    # config fingerprint covering only output-affecting settings
    # (script hash excluded so tool edits do not invalidate checkpoints)
    eng = idx["engine"]
    engine_sig = sha_bytes(json.dumps(
        {k: eng[k] for k in ("tesseract", "traineddata_sha256", "dpi",
                             "psm", "langs")},
        sort_keys=True).encode())[:16]
    idx["engine_sig"] = engine_sig
    # register-level payload groups: every capture_id sharing a sha256,
    # so duplicate payloads keep all source references
    payload_groups = {}
    for d in reg["documents"]:
        s = d.get("sha256")
        if s:
            payload_groups.setdefault(s, []).append(d["capture_id"])
    # payload-level dedup: map verified payload sha -> first completed cid
    sha_done = {}
    for k, v in idx["documents"].items():
        ps = v.get("payload_sha256")
        if ps and v.get("status") == "done" and k not in sha_done:
            sha_done[ps] = k
    done_ids = {k for k, v in idx["documents"].items()
                if v.get("status") == "done"
                and config_current(v, engine_sig)}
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
                elif actual in sha_done:
                    rec["status"] = "duplicate_of"
                    rec["duplicate_of"] = sha_done[actual]
                    rec["duplicate_capture_ids"] = sorted(
                        payload_groups.get(actual, [cid]))
                    rec["payload_sha256"] = actual
                    rec["finished_at"] = datetime.now(timezone.utc).isoformat()
                else:
                    work = WORK / cid
                    work.mkdir(parents=True, exist_ok=True)
                    imgs = page_images(payload, work)
                    od = OUTDIR / cid
                    od.mkdir(parents=True, exist_ok=True)
                    precs = []
                    suspect = []
                    seen_images = set()
                    for pno, img in imgs:
                        stem = od / f"page-{pno:03d}"
                        ok = ocr_page(img, stem)
                        pr = {"page": pno, "image_sha256": sha_file(img)}
                        if pr["image_sha256"] in seen_images:
                            pr["suspect"] = True
                            suspect.append(f"page_{pno}_duplicate_image")
                        seen_images.add(pr["image_sha256"])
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
                            pr["tsv_file"] = str(Path(str(stem) + ".tsv").relative_to(ROOT))
                            pr["tsv_sha256"] = (stem.with_suffix(".tsvsha")
                                                .read_text().strip()
                                                if stem.with_suffix(".tsvsha").exists() else None)
                        if not ok or pr.get("chars", 0) == 0:
                            pr["suspect"] = True
                            suspect.append(pno)
                        elif (pr.get("mean_conf") is not None
                              and pr["mean_conf"] < 50.0):
                            pr["suspect"] = True
                            pr["suspect_reason"] = "low_confidence"
                            suspect.append(f"page_{pno}_low_conf")
                        if not ok:
                            pr["error"] = "ocr_failed"
                        precs.append(pr)
                    rec["pages"] = precs
                    rec["pages_ocr'd"] = len(precs)
                    if (rec.get("pages_expected") is not None
                            and len(precs) != rec["pages_expected"]):
                        rec["page_count_mismatch"] = True
                        suspect.append("page_count")
                    if suspect:
                        rec["suspect_pages"] = suspect
                    rec["engine_sig"] = engine_sig
                    rec["status"] = "done"
                    rec["finished_at"] = datetime.now(timezone.utc).isoformat()
                    sha_done[actual] = cid
        except Exception as e:  # noqa: BLE001
            rec["status"] = "error"
            rec["error"] = f"{type(e).__name__}: {e}"[:200]
        merge_checkpoint(idx, cid, rec, INDEX)  # atomic, shard-safe
        n += 1
        print(cid, doc.get("symbol"), doc.get("document_class"),
              rec["status"], flush=True)
    print("DONE batch", n)


if __name__ == "__main__":
    main()
