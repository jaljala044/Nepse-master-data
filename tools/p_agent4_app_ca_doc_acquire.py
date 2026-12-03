#!/usr/bin/env python3
"""Agent-4: fetch NEPSE-app CA notice PDFs for the 70 symbols that
appear in Agent 1's 667 still-restricted P355 records.

Source identifiers: filePath values preserved in
p_agent4_nepse_app_ca_records_2026-12-02.jsonl (anonymous NEPSE app
dividend/agm endpoints). Retrieval via the same authorized
/api/nots/security/fetchFiles?fileLocation= mechanism used for the
merger-document recovery.

Preserves raw bytes + sha256 + fetch ledger. Resumable via ledger.
Originals immutable; admitted_records=0.
"""
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import nepse_client

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
RECS = EV / "p_agent4_nepse_app_ca_records_2026-12-02.jsonl"
P355 = Path("/private/tmp/p355.json")
JOIN = EV / "p_agent4_app_ca_conflict_join_2026-12-03.json"
CAPDIR = EV / "captures" / "p_agent4_app_ca_docs_2026-12-03"
LEDGER = CAPDIR / "fetch_ledger.jsonl"
OUT = EV / "p_agent4_app_ca_docs_index_2026-12-03.json"
DELAY = 0.8


def now():
    return datetime.now(timezone.utc).isoformat()


def main():
    join = json.loads(JOIN.read_text())
    syms = {j["symbol"] for j in join["joins"]}
    todo = {}
    for line in RECS.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["symbol"] not in syms:
            continue
        for d in r.get("documents") or []:
            fp = d.get("filePath")
            if fp:
                todo[fp] = {
                    "filePath": fp,
                    "encryptedId": d.get("encryptedId"),
                    "submittedDate": d.get("submittedDate"),
                    "symbols": set(),
                    "kinds": set(),
                    "application_ids": set(),
                }
    # backfill symbol/kind/appid per filePath
    for line in RECS.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["symbol"] not in syms:
            continue
        for d in r.get("documents") or []:
            fp = d.get("filePath")
            if fp in todo:
                t = todo[fp]
                t["symbols"].add(r["symbol"])
                t["kinds"].add(r["kind"])
                if r.get("application_id") is not None:
                    t["application_ids"].add(r["application_id"])

    CAPDIR.mkdir(parents=True, exist_ok=True)
    client = nepse_client.NepseClient()
    done = set()
    if LEDGER.exists():
        for line in LEDGER.read_text().splitlines():
            try:
                rec = json.loads(line)
                # only verified payloads count as done — failed fetches
                # are retried on resume
                if rec.get("sha256"):
                    done.add(rec["filePath"])
            except Exception:
                pass
    lf = open(LEDGER, "a")
    index = []
    n = 0
    for fp, meta in sorted(todo.items()):
        if fp in done:
            continue
        n += 1
        url = (client.base_url + "/api/nots/security/fetchFiles?fileLocation="
               + fp)
        rec = {"filePath": fp, "fetched_at": now(), "source_url": url,
               "symbols": sorted(meta["symbols"]),
               "kinds": sorted(meta["kinds"]),
               "application_ids": sorted(meta["application_ids"]),
               "encryptedId": meta["encryptedId"],
               "submittedDate": meta["submittedDate"]}
        try:
            r = client.client.get(url, timeout=120)
            rec["status"] = r.status_code
            rec["content_type"] = r.headers.get("content-type", "")
            if r.status_code == 200 and r.content:
                sha = hashlib.sha256(r.content).hexdigest()
                head = r.content[:4]
                if r.content[:5] == b"%PDF-":
                    ext, kind = "pdf", "pdf"
                elif head == b"\xff\xd8\xff\xe0" or head == b"\xff\xd8\xff\xe1":
                    ext, kind = "jpg", "jpeg"
                elif head == b"\x89PNG":
                    ext, kind = "png", "png"
                else:
                    rec["error"] = f"status=200 unknown_magic={head!r}"
                    lf.write(json.dumps(rec) + "\n")
                    lf.flush()
                    index.append(rec)
                    time.sleep(DELAY)
                    continue
                name = f"{sha[:16]}.{ext}"
                (CAPDIR / name).write_bytes(r.content)
                rec.update({"file": name, "sha256": sha,
                            "bytes": len(r.content),
                            "content_kind": kind})
            else:
                rec["error"] = (f"status={r.status_code} "
                                f"head={r.content[:20]!r}")
        except Exception as e:  # noqa: BLE001
            rec["status"] = None
            rec["error"] = f"{type(e).__name__}: {e}"[:200]
        lf.write(json.dumps(rec) + "\n")
        lf.flush()
        index.append(rec)
        if n % 25 == 0:
            print(f"{n} fetched, last status={rec.get('status')}",
                  flush=True)
        time.sleep(DELAY)
    lf.close()

    # merge with prior ledger for full index
    allrecs = []
    if LEDGER.exists():
        for line in LEDGER.read_text().splitlines():
            if line.strip():
                allrecs.append(json.loads(line))
    OUT.write_text(json.dumps({
        "artifact": "p_agent4_app_ca_docs_index",
        "generated": "2026-12-03", "agent": 4,
        "task": "fetch CA notice PDFs for P355-restricted symbols",
        "source": "nepalstock /api/nots/security/fetchFiles?fileLocation=",
        "symbols": sorted(syms),
        "unique_filepaths": len(todo),
        "fetched_this_run": len(index),
        "records": allrecs,
        "admitted_records": 0,
    }, ensure_ascii=False, indent=1))
    ok = sum(1 for r in allrecs if r.get("sha256"))
    print(f"total unique={len(todo)} fetched_ok={ok} "
          f"errors={len(allrecs)-ok}")


if __name__ == "__main__":
    sys.exit(main())
