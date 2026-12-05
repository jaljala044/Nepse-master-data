#!/usr/bin/env python3
"""Agent-4 OCR-recovery T03/T05 support: scan acquired PDF payloads for the
UTF-8-mojibake corruption signature (U+FFFD = EF BF BD inside binary streams).

For every document in a register JSON with local_path, verify the file bytes,
record size, sha256, PDF header, EFBFBD count, JPEG SOI count, and classify:
  CLEAN / MOJIBAKE_CORRUPTED / NOT_PDF / MISSING

Read-only. Emits evidence/p_agent4_pdf_corruption_scan_2026-12-03.json.
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT.parent  # 'Nepse Elite V3.01'
OUT = ROOT / "evidence" / "p_agent4_pdf_corruption_scan_2026-12-03.json"


def scan_file(path: Path):
    try:
        data = path.read_bytes()
    except OSError as e:
        return {"status": "MISSING", "error": str(e)[:120]}
    ef = data.count(b"\xef\xbf\xbd")
    soi = data.count(b"\xff\xd8\xff")
    is_pdf = data[:5] == b"%PDF-"
    # corruption heuristic: replacement chars present at all in a binary
    # container is already abnormal; JPEG stream without SOI is fatal.
    if not is_pdf:
        cls = "NOT_PDF"
    elif ef > 1000:
        cls = "MOJIBAKE_CORRUPTED"
    elif ef > 0:
        cls = "SUSPECT_MINOR_MOJIBAKE"
    else:
        cls = "CLEAN"
    return {
        "status": "OK", "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "is_pdf": is_pdf, "efbfbd_count": ef, "jpeg_soi_count": soi,
        "class": cls,
    }


def main():
    reg_path = Path(sys.argv[1]) if len(sys.argv) > 1 else (
        ROOT / "evidence" / "p_agent4_no_text_layer_review_register_2026-12-02.json")
    key = sys.argv[2] if len(sys.argv) > 2 else "local_path"
    reg = json.loads(reg_path.read_text())
    docs = reg.get("documents") or reg.get("records") or []
    results = []
    for i, doc in enumerate(docs):
        lp = doc.get(key)
        if not lp:
            results.append({"id": doc.get("capture_id") or doc.get("sha256"),
                            "class": "NO_LOCAL_PATH"})
            continue
        p = BASE / lp if not lp.startswith("/") else Path(lp)
        r = scan_file(p)
        r["id"] = doc.get("capture_id") or doc.get("sha256")
        r["symbol"] = doc.get("symbol")
        r["document_class"] = doc.get("document_class")
        r["source_url"] = doc.get("source_url")
        r["local_path"] = lp
        results.append(r)
        if (i + 1) % 100 == 0:
            print(f"{i+1}/{len(docs)}", flush=True)
    from collections import Counter
    counts = Counter(r.get("class") for r in results)
    OUT.write_text(json.dumps({
        "artifact": "p_agent4_pdf_corruption_scan",
        "generated": "2026-12-03", "agent": 4,
        "register": reg_path.name,
        "totals": dict(counts),
        "admitted_records": 0,
        "results": results,
    }, indent=1))
    print("DONE", dict(counts))


if __name__ == "__main__":
    main()
