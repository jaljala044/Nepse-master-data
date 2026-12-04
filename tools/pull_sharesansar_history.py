"""Pull ShareSansar-derived per-symbol history JSONs (GitHub Pages).

Endpoint used by scanner source_collector:
  https://omitnomis.github.io/ShareSansarScraper/api/history/{SYM}.json

Writes data/staging/sharesansar_history_live/{SYM}.json plus
manifest.json (sha256, rows, first/last date, status). Resumable:
existing non-empty symbol files are skipped. Review-only staging.
"""
import csv
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SM = ROOT / "security_master/security_master.csv"
OUT = ROOT / "data/staging/sharesansar_history_live"
BASE = "https://omitnomis.github.io/ShareSansarScraper/api/history/{sym}.json"
DELAY = 0.4


def symbols():
    out = []
    with open(SM, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            s = (r.get("symbol") or "").strip().upper()
            if s:
                out.append(s)
    return sorted(set(out))


def fetch(sym):
    url = BASE.format(sym=sym)
    proc = subprocess.run(
        ["curl", "-gsSL", "--http1.1", "--connect-timeout", "20",
         "--retry", "2", "-A", "Mozilla/5.0", url],
        capture_output=True, timeout=90)
    if proc.returncode != 0:
        return None, proc.stderr.decode()[:150]
    return proc.stdout, None


def summarize(raw):
    try:
        d = json.loads(raw)
    except Exception:
        return {"rows": 0, "first": None, "last": None}
    rows = d.get("rows") or []
    dates = [str(r[0])[:10] for r in rows if r]
    return {"rows": len(rows),
            "first": min(dates) if dates else None,
            "last": max(dates) if dates else None}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    syms = symbols()
    manifest = {}
    ok = fail = skip = 0
    for i, sym in enumerate(syms, 1):
        path = OUT / f"{sym}.json"
        if path.exists() and path.stat().st_size > 0:
            raw = path.read_bytes()
            manifest[sym] = {"status": "SKIPPED_EXISTING",
                             "sha256": hashlib.sha256(raw).hexdigest(),
                             **summarize(raw)}
            skip += 1
        else:
            raw, err = fetch(sym)
            if raw is None:
                manifest[sym] = {"status": "FETCH_FAILED", "error": err}
                fail += 1
            else:
                path.write_bytes(raw)
                manifest[sym] = {"status": "OK",
                                 "sha256": hashlib.sha256(raw).hexdigest(),
                                 **summarize(raw)}
                ok += 1
        if i % 25 == 0:
            print(f"{i}/{len(syms)} ok={ok} fail={fail} skip={skip}",
                  flush=True)
            (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2))
        time.sleep(DELAY)
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps({"symbols": len(syms), "ok": ok, "fail": fail,
                      "skip": skip, "out": str(OUT)}, indent=2))


if __name__ == "__main__":
    sys.exit(main())
