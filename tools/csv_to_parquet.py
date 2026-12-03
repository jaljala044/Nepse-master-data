#!/usr/bin/env python3
"""Convert the master-dataset CSV partitions to parquet via duckdb.

Preserves directory structure under <out>/<partition>/<relpath>.parquet.
Writes a manifest JSON with per-file row counts and output sha256.
"""
import argparse
import hashlib
import json
from pathlib import Path

import duckdb

PARTITIONS = ["verified", "partially_verified", "quarantine", "security_master"]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--out", default="dataset_parquet")
    args = ap.parse_args()
    root = Path(args.root)
    out_root = root / args.out
    manifest = {"kind": "dataset_parquet_manifest", "files": [], "errors": []}
    csvs = []
    for part in PARTITIONS:
        d = root / part
        if d.is_dir():
            csvs += sorted(d.rglob("*.csv"))
    print(f"{len(csvs)} csv files")
    con = duckdb.connect()
    for i, src in enumerate(csvs):
        rel = src.relative_to(root)
        dst = out_root / rel.with_suffix(".parquet")
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            con.execute(
                "COPY (SELECT * FROM read_csv_auto(?, header=true, "
                "all_varchar=false)) TO ? (FORMAT PARQUET)",
                [str(src), str(dst)])
            rows = con.execute(
                "SELECT count(*) FROM parquet_scan(?)", [str(dst)]
            ).fetchone()[0]
            manifest["files"].append({
                "src": str(rel), "dst": str(dst.relative_to(root)),
                "rows": rows, "sha256": sha256_file(dst),
                "bytes": dst.stat().st_size,
            })
        except Exception as e:  # noqa: BLE001 - record and continue
            manifest["errors"].append({"src": str(rel), "err": str(e)[-500:]})
            print(f"[{i+1}/{len(csvs)}] FAIL {rel}: {e}")
            continue
        if (i + 1) % 20 == 0:
            print(f"[{i+1}/{len(csvs)}] ...")
    out_json = root / "evidence" / "dataset_parquet_manifest.json"
    out_json.write_text(json.dumps(manifest, indent=1) + "\n")
    total = sum(f["bytes"] for f in manifest["files"])
    print(f"done: {len(manifest['files'])} files, {total/1e9:.2f} GB parquet, "
          f"{len(manifest['errors'])} errors -> {out_json}")
    return 1 if manifest["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
