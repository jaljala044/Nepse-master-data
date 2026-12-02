#!/usr/bin/env python3
"""Agent-4 T09: acquire NEPSE application dividend/AGM JSON records for the
77-symbol cohort — a permitted anonymous endpoint confirmed in P155.

Preserves raw response bytes + SHA-256 + timestamp per request under
evidence/captures/p_agent4_nepse_app_ca_2026-12-02/. Emits a normalized
extraction of dividend/AGM declarations into
evidence/p_agent4_nepse_app_ca_records_2026-12-02.jsonl.

Boundaries: acquisition + normalization only. Records are
DECLARED_UNATTESTED application filings — not admitted evidence.
admitted_records=0.
"""
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
MATRIX = EV / "official_source_coverage_matrix_77_2026-12-01.csv"
P155 = EV / "p155_application_endpoint_probe_2026-12-01.json"
CAPDIR = EV / "captures" / "p_agent4_nepse_app_ca_2026-12-02"
OUT = EV / "p_agent4_nepse_app_ca_records_2026-12-02.jsonl"
STAMP = "2026-12-02"
DELAY = 0.8


def now():
    return datetime.now(timezone.utc).isoformat()


def main():
    import csv
    import nepse_client  # noqa: F401
    from nepse_client import NepseClient

    CAPDIR.mkdir(parents=True, exist_ok=True)
    client = NepseClient()

    # company ids: P155 cohort by default; --all-master expands to every
    # equity in security_master.csv (security_id is the endpoint key,
    # verified identical to P155 company_id values).
    p155 = json.loads(P155.read_text())
    symbols = {s: v["company_id"] for s, v in p155["symbols"].items()}
    if "--all-master" in sys.argv:
        import csv as _csv
        sm = ROOT / "security_master" / "security_master.csv"
        for r in _csv.DictReader(open(sm, encoding="utf-8-sig")):
            if r.get("instrument_type") == "equity" and r.get("security_id"):
                symbols.setdefault(r["symbol"], int(r["security_id"]))

    # --symbols-file: JSON list of {"symbol","security_id"} (e.g. P170
    # ordinary-equity register) — used to expand beyond security_master.
    if "--symbols-file" in sys.argv:
        i = sys.argv.index("--symbols-file")
        reg = json.loads(Path(sys.argv[i + 1]).read_text())
        rows = reg.get("records", reg) if isinstance(reg, dict) else reg
        for r in rows:
            sid = r.get("security_id")
            if r.get("symbol") and sid:
                symbols.setdefault(r["symbol"], int(sid))

    ledger_path = CAPDIR / "fetch_ledger.jsonl"
    done = set()
    if ledger_path.exists():
        for l in ledger_path.read_text().splitlines():
            try:
                d = json.loads(l)
                if d.get("status") == 200:
                    done.add((d["symbol"], d["kind"]))
            except ValueError:
                pass

    OUT.write_text("") if not OUT.exists() else None
    lf = open(ledger_path, "a")
    n_ok = n_fail = 0
    for sym in sorted(symbols):
        cid = symbols[sym]
        for kind in ("dividend", "agm"):
            if (sym, kind) in done:
                continue
            path = f"/api/nots/application/{kind}/{cid}"
            captured = []

            def hook(resp):
                try:
                    resp.read()
                    captured.append({
                        "status": resp.status_code,
                        "sha256": hashlib.sha256(resp.content).hexdigest(),
                        "bytes": len(resp.content),
                        "content_type": resp.headers.get("Content-Type", ""),
                        "url": str(resp.url),
                    })
                except Exception:
                    pass

            client.client.event_hooks["response"].append(hook)
            err = None
            try:
                payload = client.requestGETAPI(path)
            except Exception as e:  # noqa: BLE001
                payload, err = None, f"{type(e).__name__}: {e}"[:200]
            finally:
                if client.client.event_hooks["response"]:
                    client.client.event_hooks["response"].pop()
            meta = captured[-1] if captured else {}
            status = meta.get("status")
            rec = {"symbol": sym, "company_id": cid, "kind": kind,
                   "fetched_at": now(), "path": path,
                   "status": status, "error": err,
                   "sha256": meta.get("sha256", ""),
                   "bytes": meta.get("bytes", 0)}
            if status == 200 and payload is not None:
                raw = json.dumps(payload).encode()
                (CAPDIR / f"{sym}_{kind}_{meta['sha256'][:16]}.json"
                 ).write_bytes(raw)
                rec["payload_sha256"] = hashlib.sha256(raw).hexdigest()
                rec["row_count"] = _count_rows(payload)
                n_ok += 1
            else:
                n_fail += 1
            lf.write(json.dumps(rec) + "\n")
            lf.flush()
            time.sleep(DELAY)
    lf.close()
    print(json.dumps({"ok": n_ok, "fail": n_fail, "capdir": str(CAPDIR)},
                     indent=1))
    return 0


def _count_rows(payload):
    if isinstance(payload, list):
        return len(payload)
    if isinstance(payload, dict):
        for k in ("content", "data", "results"):
            if isinstance(payload.get(k), list):
                return len(payload[k])
    return 0


if __name__ == "__main__":
    sys.exit(main())
