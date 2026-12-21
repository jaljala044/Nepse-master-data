#!/usr/bin/env python3
"""L4/T09 — versioned packaging for the P341 turnover-corroboration
research artifact (nepse-turnover-corroboration/1).

Validates the Agent-1 P341 corroboration CSV end-to-end, then embeds it
into a release-bundle payload as ``certification/corroboration_<tag>.csv``
with fully recomputed manifest bindings (files[], payload_sha256,
dataset_sha256). Both supported consumers then pick it up through the
standard authenticated path:

- staging_release_refresh.py imports it as a typed DuckDB table;
- canonical_history_consumer.py hash-verifies it as part of the
  payload_sha256 set inside an ADMITTED_FOR_RESEARCH bundle.

Fail-closed: any validation defect aborts before writing output.

Usage:
  python3 tools/package_turnover_corroboration.py \
      --csv evidence/agent1_p341/p341_agent8_turnover_corroboration_2026-12-03.csv \
      --handoff evidence/agent1_p341/p341_cross_agent_handoff_2026-12-03.json \
      --manifest /tmp/consroot/staging_bundle_rel-2026-01-05a_2026-01-05c.json \
      --payload-dir /tmp/consroot/payload_a \
      --out-manifest /tmp/consroot/staging_bundle_..._corr.json \
      --out-payload-dir /tmp/consroot/payload_corr
"""
import argparse
import csv
import hashlib
import io
import json
import re
import shutil
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

CORROBORATION_CONTRACT = "nepse-turnover-corroboration/1"
REQUIRED = ["symbol", "security_id", "trade_date",
            "agent8_source_turnover", "official_turnover",
            "official_evidence_sha256", "verdict"]
VERDICTS = {"EXACT_AGREE", "MISMATCH", "OFFICIAL_ROW_MISSING"}


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _dec(v):
    try:
        value = Decimal(str(v).strip())
        return value if value.is_finite() and value >= 0 else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def validate_corroboration(csv_path: Path, handoff_path: Path) -> dict:
    raw = csv_path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    hand = json.loads(handoff_path.read_text())
    sec = (hand.get("agent8_turnover_present_not_carried") or {})
    declared = sec.get("corroboration_csv_sha256")
    if not isinstance(declared, str) or not re.fullmatch(r"[0-9a-f]{64}", declared):
        raise SystemExit("corroboration_handoff_sha256_missing_or_invalid")
    if declared != sha:
        raise SystemExit(
            f"corroboration_sha256_mismatch:{sha}!={declared}")
    with io.StringIO(raw.decode("utf-8-sig"), newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise SystemExit("corroboration_empty")
    cols = set(rows[0].keys())
    missing = [c for c in REQUIRED if c not in cols]
    if missing:
        raise SystemExit(f"corroboration_missing_columns:{missing}")
    seen, verdicts = set(), {}
    n_exact = 0
    for i, r in enumerate(rows):
        k = (r["symbol"].strip().upper(), r["security_id"].strip(),
             r["trade_date"].strip())
        if k in seen:
            raise SystemExit(f"corroboration_duplicate_key:row{i}:{k}")
        seen.add(k)
        v = r["verdict"].strip()
        if v not in VERDICTS:
            raise SystemExit(f"corroboration_bad_verdict:row{i}:{v}")
        verdicts[v] = verdicts.get(v, 0) + 1
        if not re.fullmatch(r"[0-9a-f]{64}",
                            r["official_evidence_sha256"].strip()):
            raise SystemExit(
                f"corroboration_bad_evidence_sha:row{i}")
        a8, off = (_dec(r["agent8_source_turnover"]),
                   _dec(r["official_turnover"]))
        if v == "EXACT_AGREE":
            if a8 is None or off is None or a8 != off:
                raise SystemExit(
                    f"corroboration_exact_agree_violation:row{i}:{k}")
            n_exact += 1
        elif v == "MISMATCH":
            if a8 is None or off is None or a8 == off:
                raise SystemExit(
                    f"corroboration_mismatch_violation:row{i}:{k}")
    exp_exact = sec.get("exact_agree")
    if exp_exact is not None and n_exact != int(exp_exact):
        raise SystemExit(
            f"corroboration_exact_agree_count:{n_exact}!={exp_exact}")
    return {"contract": CORROBORATION_CONTRACT,
            "csv_sha256": sha, "rows": len(rows),
            "verdicts": verdicts,
            "handoff_sha256": _sha256_file(handoff_path)}


def repackage(manifest_path: Path, payload_dir: Path,
              corr_rel: str, corr_bytes: bytes,
              out_manifest: Path, out_payload: Path,
              bundle_id: str) -> dict:
    m = json.loads(manifest_path.read_text())
    if m.get("kind") != "staging_release_bundle":
        raise SystemExit("not_a_release_bundle")
    # consumer requires ^staging_bundle_rel-\d{4}-\d{2}-\d{2}[a-z]_
    # \d{4}-\d{2}-\d{2}[a-z]$ — caller supplies a compliant distinct id
    if not re.fullmatch(
            r"staging_bundle_rel-\d{4}-\d{2}-\d{2}[a-z]_"
            r"\d{4}-\d{2}-\d{2}[a-z]", bundle_id):
        raise SystemExit(f"bundle_id_not_consumer_compliant:{bundle_id}")
    # copy payload, add corroboration file
    if out_payload.exists():
        shutil.rmtree(out_payload)
    shutil.copytree(payload_dir, out_payload)
    dest = out_payload / corr_rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(corr_bytes)
    sha = hashlib.sha256(corr_bytes).hexdigest()
    nrows = sum(1 for _ in open(dest, "rb")) - 1
    entry = {"bytes": len(corr_bytes), "hash_ok": True,
             "path": corr_rel, "present": True,
             "rows": nrows, "sha256": sha}
    m["files"] = [f for f in m["files"] if f.get("path") != corr_rel]
    m["files"].append(entry)
    m["files"].sort(key=lambda f: f["path"])
    m["payload_sha256"][corr_rel] = sha
    # recompute dataset digest exactly like producer/consumer
    actual = {}
    for f in m["files"]:
        fp = out_payload / f["path"]
        if not fp.is_file():
            raise SystemExit(f"payload_missing_after_copy:{f['path']}")
        actual[f["path"]] = _sha256_file(fp)
        if actual[f["path"]] != f["sha256"]:
            raise SystemExit(f"payload_hash_drift:{f['path']}")
    m["dataset_sha256"] = hashlib.sha256(
        "".join(f"{p}:{actual[p]}\n" for p in sorted(actual))
        .encode()).hexdigest()
    m["bundle_id"] = bundle_id
    m.setdefault("restrictions", []).append(
        "turnover corroboration is dual-source research evidence; "
        "does not change certification dims or admission state")
    out_manifest.parent.mkdir(parents=True, exist_ok=True)
    out_manifest.write_text(json.dumps(m, indent=1) + "\n")
    return {"bundle_id": m["bundle_id"],
            "dataset_sha256": m["dataset_sha256"],
            "files": len(m["files"]),
            "corroboration_sha256": sha}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv", required=True, type=Path)
    ap.add_argument("--handoff", required=True, type=Path)
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--payload-dir", required=True, type=Path)
    ap.add_argument("--out-manifest", required=True, type=Path)
    ap.add_argument("--out-payload-dir", required=True, type=Path)
    ap.add_argument("--tag", default="p341")
    ap.add_argument("--bundle-id", required=True,
                    help="consumer-compliant bundle id, e.g. "
                         "staging_bundle_rel-2026-01-05a_2026-01-05e")
    args = ap.parse_args()
    info = validate_corroboration(args.csv, args.handoff)
    corr_rel = f"certification/corroboration_{args.tag}.csv"
    res = repackage(args.manifest, args.payload_dir, corr_rel,
                    args.csv.read_bytes(),
                    args.out_manifest, args.out_payload_dir,
                    args.bundle_id)
    res["validation"] = info
    print(json.dumps({"ok": True, **res}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
