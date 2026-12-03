"""Dry-run quarantine inventory reconciliation. Emits no admitted records."""
import csv, hashlib, json
from pathlib import Path

def read(path):
    with Path(path).open(newline="",encoding="utf-8-sig") as f:
        rows=list(csv.DictReader(f))
    if not rows: raise ValueError(f"empty inventory: {path}")
    return rows

def dry_run(exception_path, comparison_path, inverted_path):
    exceptions=read(exception_path); comparisons=read(comparison_path); inverted=read(inverted_path)
    key=lambda r:(r["symbol"],r["date"] if "date" in r else r["trade_date"])
    ek=[key(r) for r in exceptions]; ck=[key(r) for r in comparisons]; ik=[key(r) for r in inverted]
    if len(ek)!=len(set(ek)): raise ValueError("duplicate exception keys")
    if len(ck)!=len(set(ck)): raise ValueError("duplicate comparison keys")
    if set(ek)!=set(ck): raise ValueError("comparison coverage differs from exception inventory")
    if not set(ik)<=set(ek): raise ValueError("inverted inventory contains unknown key")
    def digest(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    files=[exception_path,comparison_path,inverted_path]
    return {"exception_rows":len(ek),"comparison_rows":len(ck),"inverted_rows":len(ik),
      "unmatched_comparisons":0,"admitted":0,"held":len(ek),
      "source_sha256":{str(p):digest(p) for p in files},
      "status":"DRY_RUN_ONLY_NO_PROMOTION"}
