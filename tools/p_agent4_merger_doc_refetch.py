#!/usr/bin/env python3
"""Agent-4 OCR-recovery T02: re-fetch the 39 merger-review PDFs from the
NEPSE app fetchFiles endpoint using the fileLocation identifiers preserved
in the human-review package.

Motivation: committed captures contain UTF-8-mojibake-corrupted binary
streams (EF BF BD replacement chars inside JPEG/DCT streams). The upstream
endpoint serves clean bytes; re-acquisition is the authorized retrieval
path. Originals are preserved untouched; recovered bytes land in a NEW
capture dir with a fetch ledger binding news_id -> fileLocation -> sha256.

admitted_records=0. Research acquisition only.
"""
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import nepse_client

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "evidence" / "p_agent4_merger_human_review_package_2026-12-02.json"
CAPDIR = ROOT / "evidence" / "captures" / "p_agent4_merger_docs_recovered_2026-12-03"
LEDGER = CAPDIR / "fetch_ledger.jsonl"
OUT = ROOT / "evidence" / "p_agent4_merger_docs_recovered_index_2026-12-03.json"
DELAY = 0.8


def now():
    return datetime.now(timezone.utc).isoformat()


def corruption_score(data: bytes) -> dict:
    return {
        "efbfbd_count": data.count(b"\xef\xbf\xbd"),
        "jpeg_soi_count": data.count(b"\xff\xd8\xff"),
        "pdf_header": data[:5] == b"%PDF-",
    }


def main():
    pkg = json.loads(PKG.read_text())
    CAPDIR.mkdir(parents=True, exist_ok=True)
    client = nepse_client.NepseClient()
    done = set()
    if LEDGER.exists():
        for line in LEDGER.read_text().splitlines():
            try:
                done.add(json.loads(line)["news_id"])
            except Exception:
                pass
    lf = open(LEDGER, "a")
    index = []
    for doc in pkg["documents"]:
        nid = doc["news_id"]
        if nid in done:
            continue
        fp = doc["filePath"]
        url = (client.base_url + "/api/nots/security/fetchFiles?fileLocation="
               + fp)
        rec = {"news_id": nid, "file_location": fp, "fetched_at": now(),
               "source_url": url, "prior_sha256": doc["pdf_sha256"],
               "prior_bytes": doc["bytes"]}
        try:
            r = client.client.get(url, timeout=120)
            rec["status"] = r.status_code
            rec["content_type"] = r.headers.get("content-type", "")
            if r.status_code == 200 and r.content[:5] == b"%PDF-":
                sha = hashlib.sha256(r.content).hexdigest()
                name = f"{nid}_{sha[:16]}.pdf"
                (CAPDIR / name).write_bytes(r.content)
                rec.update({
                    "file": f"evidence/captures/p_agent4_merger_docs_recovered_2026-12-03/{name}",
                    "sha256": sha, "bytes": len(r.content),
                    "corruption": corruption_score(r.content),
                    "sha_changed_vs_prior": sha != doc["pdf_sha256"],
                })
            else:
                rec["error"] = f"status={r.status_code} head={r.content[:20]!r}"
        except Exception as e:  # noqa: BLE001
            rec["status"] = None
            rec["error"] = f"{type(e).__name__}: {e}"[:200]
        lf.write(json.dumps(rec) + "\n")
        lf.flush()
        index.append(rec)
        print(nid, rec.get("status"), rec.get("sha256", "")[:12],
              rec.get("corruption"), flush=True)
        time.sleep(DELAY)
    lf.close()
    OUT.write_text(json.dumps({
        "artifact": "p_agent4_merger_docs_recovered_index",
        "generated": "2026-12-03",
        "agent": 4,
        "task": "T02 re-acquisition of UTF-8-corrupted merger PDFs",
        "source": "nepalstock /api/nots/security/fetchFiles?fileLocation=",
        "admitted_records": 0,
        "records": index,
    }, indent=1))


if __name__ == "__main__":
    sys.exit(main())
