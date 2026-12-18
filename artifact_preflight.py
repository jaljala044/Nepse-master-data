"""Read-only archive evidence preflight; never releases quarantine."""
import argparse
import csv
import hashlib
import io
import json
import zipfile
from collections import Counter
from pathlib import Path
from master_admission import registry

EXCEPTION_SHA = "c93ead6a5c6e605d7dbc0011e937e699a7bbae58ab692990076f09f207ef3685"
REPEAT_SHA = "4b8b7c27c642fee768eb3b031928e785a5ef296dc346b4d5c3b8212ba09def67"

def verify(path, expected):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    if h.hexdigest() != expected:
        raise ValueError("artifact digest mismatch")

def preflight(exception_zip, repeat_zip, registry_bytes):
    symbols = {r["symbol"] for r in registry(registry_bytes).values()}
    verify(exception_zip, EXCEPTION_SHA)
    verify(repeat_zip, REPEAT_SHA)
    with zipfile.ZipFile(exception_zip) as z:
        with z.open("ohlcv_exception_ledger.csv") as f:
            exceptions = list(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")))
        with z.open("ohlcv-archive-audit.json") as f:
            archive = json.load(f)
    ids = {r["exception_id"] for r in exceptions}
    keys = {(r["symbol"],r["trade_date"]) for r in exceptions}
    if len(exceptions)!=1339 or len(ids)!=1339 or len(keys)!=1339:
        raise ValueError("exception scope mismatch")
    pairs, endpoints, affected = set(), set(), set()
    equity_pairs = 0
    with zipfile.ZipFile(repeat_zip) as z:
        with z.open("repeated_adjacent_ohlcv_candidates.csv") as f:
            for r in csv.DictReader(io.TextIOWrapper(f,encoding="utf-8")):
                key = (r["repository"],r["path"],r["previous_csv_line"],r["current_csv_line"])
                if key in pairs:
                    raise ValueError("duplicate repeated pair identity")
                pairs.add(key)
                affected.add(r["symbol"])
                equity_pairs += r["symbol"] in symbols
                endpoints.update((r["symbol"],d) for d in (r["previous_date"],r["current_date"]))
    if len(pairs)!=196784:
        raise ValueError("repeat scope mismatch")
    coverage = {}
    for repo, snapshot in archive["repositories"].items():
        files = [r for r in snapshot["files"] if r["symbol"] in symbols]
        coverage[repo] = {"files":len(files),"rows":sum(r["rows"] for r in files),
                          "invalid_rows":sum(len(r["invalid_rows"]) for r in files),
                          "missing_symbols":sorted(symbols-{r["symbol"] for r in files})}
    return {"exception_records":len(exceptions),"exception_dispositions":dict(Counter(r["disposition"] for r in exceptions)),
            "equity_exceptions":sum(r["symbol"] in symbols for r in exceptions),
            "repeat_pairs":len(pairs),"repeat_symbols":len(affected),"repeat_endpoint_keys":len(endpoints),
            "equity_repeat_pairs":equity_pairs,"equity_endpoint_keys":sum(s in symbols for s,d in endpoints),
            "shared_keys":sorted(keys & endpoints),"coverage":coverage,
            "separate_1368_inventory_joined":False,"lifecycle_hold_inventory_joined":False,
            "admitted":0,"status":"HOLD_INCOMPLETE_EVIDENCE"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("exceptions","repeats","registry"):
        p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(preflight(a.exceptions,a.repeats,a.registry.read_bytes()),indent=2))
