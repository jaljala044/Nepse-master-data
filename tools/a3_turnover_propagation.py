#!/usr/bin/env python3
"""A3 P0 turnover certification — evidence-backed propagation overlay.

Builds a per-record turnover-evidence overlay for the successor
certification generation. Every status is derived only from
hash-verified, Decimal-exact evidence; nothing is estimated,
interpolated or zero-filled.

Inputs (all fail-closed):
  --ledger     canonical_record_certification_<stamp>.csv
               (turnover_evidence dimension per record)
  --sidecar    canonical_record_turnover_<stamp>.csv
               (generation-bound turnover values)
  --corroboration  P341 official-source corroboration CSV
               (optional; EXACT_AGREE verdicts only)
  --fs-index   floorsheet index JSONL files from
               a3_turnover_floorsheet_index.py (repeatable)

Output overlay columns:
  symbol, security_id, trade_date,
  turnover_status, turnover_value, ledger_turnover_evidence,
  corroboration, floorsheet_sources, floorsheet_candidate,
  sidecar_sha256

turnover_status values:
  CORROBORATED_OFFICIAL      - P341 EXACT_AGREE, Decimal-exact triple match
  CORROBORATED_FLOORSHEET    - >=1 independent floorsheet source sums
                               Decimal-exact to the sidecar value
  ROUNDING_VARIANCE          - no exact agreement, but every present
                               floorsheet source is mutually consistent
                               and within <1.0 of the sidecar value
                               (per-transaction paisa rounding);
                               flagged for review, never agreement
  SINGLE_SOURCE              - sidecar-carried, no independent agreement
  FLOORSHEET_CONFLICT        - sidecar-carried but an independent
                               floorsheet source disagrees (review)
  MISSING                    - SOURCE_TURNOVER_MISSING; never zero-filled

floorsheet_candidate (MISSING rows only): exact Decimal sum when >=2
independent floorsheet sources agree — candidate evidence for Agent-8
adjudication, NOT an admitted value.

Research-only: admitted_records=0.
"""
import argparse
import csv
import hashlib
import json
import os
import sys
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path

OVERLAY_FIELDS = [
    "symbol", "security_id", "trade_date", "turnover_status",
    "turnover_value", "ledger_turnover_evidence", "corroboration",
    "floorsheet_sources", "floorsheet_candidate", "floorsheet_detail",
    "floorsheet_verdicts", "sidecar_sha256",
]

FS_SOURCES = ("kaggle", "hf", "chukul")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dec(v):
    if v is None:
        return None
    try:
        d = Decimal(str(v).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None
    return d if d.is_finite() else None


def dec_str(d: Decimal) -> str:
    return format(d.normalize(), "f")


def load_sidecar(path: Path):
    """{(symbol, security_id, trade_date): Decimal} — duplicates reject."""
    out = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            k = (r["symbol"].strip(), r["security_id"].strip(),
                 r["trade_date"].strip())
            if k in out:
                raise ValueError(f"duplicate_sidecar_key:{k}")
            v = dec(r.get("turnover"))
            if v is None:
                raise ValueError(f"non_decimal_sidecar_turnover:{k}")
            out[k] = v
    return out


def load_ledger(path: Path):
    """[(symbol, security_id, trade_date, turnover_evidence)] in order."""
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            rows.append((r["symbol"].strip(), r["security_id"].strip(),
                         r["trade_date"].strip(),
                         (r.get("turnover_evidence") or "").strip()))
    return rows


def load_corroboration(path: Path):
    """{(symbol, security_id, trade_date): official_turnover Decimal}
    EXACT_AGREE rows only; any other verdict is a hard error."""
    out = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if (r.get("verdict") or "").strip() != "EXACT_AGREE":
                raise ValueError(
                    f"non_exact_corroboration_verdict:{r}")
            k = (r["symbol"].strip(), r["security_id"].strip(),
                 r["trade_date"].strip())
            if k in out:
                raise ValueError(f"duplicate_corroboration_key:{k}")
            v = dec(r.get("official_turnover"))
            a = dec(r.get("agent8_source_turnover"))
            if v is None or a is None:
                raise ValueError(f"non_decimal_corroboration:{k}")
            if a != v:
                raise ValueError(f"corroboration_amounts_not_equal:{k}")
            out[k] = v
    return out


def load_fs_index(paths):
    """{(symbol, trade_date): {source: (Decimal, rows)}} from JSONL."""
    idx = {}
    for p in paths:
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                r = json.loads(line)
                src = r.get("source")
                if src not in FS_SOURCES:
                    raise ValueError(f"unknown_floorsheet_source:{src}")
                v = dec(r.get("turnover"))
                if v is None:
                    raise ValueError(f"non_decimal_floorsheet:{r}")
                k = (r["symbol"].strip().upper(),
                     r["trade_date"].strip())
                slot = idx.setdefault(k, {})
                if src in slot:
                    raise ValueError(f"duplicate_floorsheet_key:{k}:{src}")
                slot[src] = (v, int(r.get("rows", 0)))
    return idx


def verified_fs_index(paths, expected_sha256):
    """Verify each index file against its declared digest, then load.

    Returns (index, {path: sha256}). Any count mismatch or digest
    mismatch fails closed before any index value is used.
    """
    paths = [Path(p) for p in paths]
    if len(expected_sha256) != len(paths):
        raise ValueError(
            "fs-index digest count must equal index file count "
            f"({len(expected_sha256)} vs {len(paths)})")
    digests = {}
    for p, expected in zip(paths, expected_sha256):
        actual = sha256_file(p)
        if actual.lower() != str(expected).strip().lower():
            raise ValueError(f"fs_index_sha256_mismatch:{p}")
        digests[str(p)] = actual
    return load_fs_index(paths), digests


def fs_verdicts(sidecar_val: Decimal, fs_slot: dict):
    """(agreeing_sources, conflicting_sources, rounding_sources)
    Decimal-exact agreement; |diff| < 1.0 with all present sources
    mutually consistent is ROUNDING_VARIANCE, never agreement."""
    agree, conflict, rounding = [], [], []
    present = [fs_slot[s][0] for s in FS_SOURCES if s in fs_slot]
    mutually_consistent = len({dec_str(v) for v in present}) <= 1
    for src in FS_SOURCES:
        if src not in fs_slot:
            continue
        val, _rows = fs_slot[src]
        if val == sidecar_val:
            agree.append(src)
        elif mutually_consistent and abs(val - sidecar_val) < 1:
            rounding.append(src)
        else:
            conflict.append(src)
    return agree, conflict, rounding


def fs_candidate(fs_slot: dict):
    """Decimal sum only when >=2 independent sources agree exactly."""
    if len(fs_slot) < 2:
        return None
    vals = {dec_str(v[0]) for v in fs_slot.values()}
    if len(vals) != 1:
        return None
    return next(iter(vals))



def floorsheet_source_values(fs_slot: dict) -> str:
    """Keep the legacy source=value serialization consumed by Agent 8."""
    return ";".join(
        f"{src}={dec_str(fs_slot[src][0])}" for src in sorted(fs_slot))


def floorsheet_verdicts(fs_slot: dict, sidecar_val: Decimal | None = None) -> str:
    """Return per-source comparison verdicts in a separate overlay column."""
    if not fs_slot:
        return ""
    if sidecar_val is None:
        return ";".join(
            f"{src}=NO_SIDECAR_COMPARISON" for src in sorted(fs_slot))
    agree, conflict, rounding = fs_verdicts(sidecar_val, fs_slot)
    verdict_by_source = {}
    verdict_by_source.update({src: "EXACT_AGREE" for src in agree})
    verdict_by_source.update({src: "ROUNDING_VARIANCE" for src in rounding})
    verdict_by_source.update({src: "CONFLICT" for src in conflict})
    return ";".join(
        f"{src}={verdict_by_source[src]}" for src in sorted(fs_slot))


def classify(key, ledger_te, sidecar, corr, fsidx):
    """Return overlay field dict for one canonical record."""
    sym, sid, td = key
    fs_slot = fsidx.get((sym.upper(), td), {})
    rec = {
        "symbol": sym, "security_id": sid, "trade_date": td,
        "ledger_turnover_evidence": ledger_te,
        "turnover_value": "",
        "corroboration": "",
        "floorsheet_sources": "",
        "floorsheet_candidate": "",
        "floorsheet_detail": floorsheet_source_values(fs_slot),
        "floorsheet_verdicts": "",
        "turnover_status": "",
    }
    if fs_slot:
        rec["floorsheet_sources"] = ";".join(sorted(fs_slot))
    if ledger_te == "SOURCE_TURNOVER_MISSING":
        rec["floorsheet_verdicts"] = floorsheet_verdicts(fs_slot)
        rec["turnover_status"] = "MISSING"
        cand = fs_candidate(fs_slot)
        if cand is not None:
            rec["floorsheet_candidate"] = cand
        return rec
    if ledger_te != "SOURCE_TURNOVER_PRESENT_NOT_CARRIED":
        rec["floorsheet_verdicts"] = floorsheet_verdicts(fs_slot)
        rec["turnover_status"] = "LEDGER_DIMENSION_UNKNOWN"
        return rec
    val = sidecar.get(key)
    if val is None:
        # bijection violation — fail closed, never fabricate
        rec["floorsheet_verdicts"] = floorsheet_verdicts(fs_slot)
        rec["turnover_status"] = "BIJECTION_VIOLATION"
        return rec
    rec["turnover_value"] = dec_str(val)
    rec["floorsheet_verdicts"] = floorsheet_verdicts(fs_slot, val)
    if key in corr:
        if corr[key] == val:
            rec["turnover_status"] = "CORROBORATED_OFFICIAL"
            rec["corroboration"] = "p341_exact_agree"
            return rec
        rec["turnover_status"] = "CORROBORATION_CONFLICT"
        return rec
    agree, conflict, rounding = fs_verdicts(val, fs_slot)
    if rounding and not agree and not conflict:
        rec["turnover_status"] = "ROUNDING_VARIANCE"
    elif conflict and not agree:
        rec["turnover_status"] = "FLOORSHEET_CONFLICT"
    elif agree:
        rec["turnover_status"] = "CORROBORATED_FLOORSHEET"
    else:
        rec["turnover_status"] = "SINGLE_SOURCE"
    return rec


def atomic_write_text(path: Path, content: str):
    """Write one complete file via same-directory temp and atomic replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="." + path.name + ".",
                                    suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise


def validate_ledger_sidecar_bijection(ledger_rows, sidecar):
    """Require unique ledger keys and exact sidecar coverage for eligible rows."""
    seen = set()
    eligible = set()
    for sym, sid, td, evidence in ledger_rows:
        key = (sym, sid, td)
        if key in seen:
            raise ValueError(f"duplicate_ledger_key:{key}")
        seen.add(key)
        if evidence == "SOURCE_TURNOVER_PRESENT_NOT_CARRIED":
            eligible.add(key)
    side_keys = set(sidecar)
    if side_keys != eligible:
        missing = sorted(eligible - side_keys)
        unexpected = sorted(side_keys - eligible)
        raise ValueError(
            "ledger_sidecar_bijection_violation:"
            f"missing_sidecar={len(missing)}:"
            f"unexpected_sidecar={len(unexpected)}:"
            f"unexpected_examples={unexpected[:5]}")
    return {"ledger_keys": len(seen), "eligible_keys": len(eligible),
            "sidecar_keys": len(side_keys)}


def build_overlay(ledger_rows, sidecar, corr, fsidx, sidecar_sha):
    out = []
    counts = {}
    side_keys = set(sidecar)
    for sym, sid, td, te in ledger_rows:
        key = (sym, sid, td)
        rec = classify(key, te, sidecar, corr, fsidx)
        rec["sidecar_sha256"] = sidecar_sha
        counts[rec["turnover_status"]] = \
            counts.get(rec["turnover_status"], 0) + 1
        out.append(rec)
    # sidecar rows absent from ledger are a bijection violation upstream;
    # surface them rather than silently dropping
    ledger_keys = {(s, i, d) for s, i, d, _ in ledger_rows}
    orphans = sorted(side_keys - ledger_keys)
    return out, counts, orphans


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--sidecar", required=True)
    ap.add_argument("--corroboration", default=None)
    ap.add_argument("--fs-index", action="append", default=[])
    ap.add_argument("--fs-index-sha256", action="append", default=[],
                    help="Declared SHA-256 per --fs-index file, same order; "
                         "required whenever --fs-index is used")
    ap.add_argument("--out", required=True)
    ap.add_argument("--summary", default=None)
    args = ap.parse_args()


    side_p = Path(args.sidecar)
    side_sha_before = sha256_file(side_p)
    sidecar = load_sidecar(side_p)
    side_sha = sha256_file(side_p)
    if side_sha != side_sha_before:
        raise ValueError("sidecar_changed_while_reading")
    ledger_p = Path(args.ledger)
    ledger_sha_before = sha256_file(ledger_p)
    ledger_rows = load_ledger(ledger_p)
    ledger_sha = sha256_file(ledger_p)
    if ledger_sha != ledger_sha_before:
        raise ValueError("ledger_changed_while_reading")
    corr = {}
    corr_sha = None
    if args.corroboration:
        corr_p = Path(args.corroboration)
        corr_sha_before = sha256_file(corr_p)
        corr = load_corroboration(corr_p)
        corr_sha = sha256_file(corr_p)
        if corr_sha != corr_sha_before:
            raise ValueError("corroboration_changed_while_reading")
    bijection = validate_ledger_sidecar_bijection(ledger_rows, sidecar)
    fs_digests = {}
    if args.fs_index:
        fsidx, fs_digests = verified_fs_index(
            args.fs_index, args.fs_index_sha256)
    else:
        fsidx = {}

    overlay, counts, orphans = build_overlay(
        ledger_rows, sidecar, corr, fsidx, side_sha)


    import io
    buffer = io.StringIO(newline="")
    w = csv.DictWriter(buffer, fieldnames=OVERLAY_FIELDS)
    w.writeheader()
    for rec in overlay:
        w.writerow({k: rec.get(k, "") for k in OVERLAY_FIELDS})
    overlay_text = buffer.getvalue()

    summary = {
        "kind": "a3_turnover_evidence_propagation",
        "ledger_rows": len(ledger_rows),
        "ledger_sha256": ledger_sha,
        "ledger_sidecar_bijection": bijection,
        "sidecar_rows": len(sidecar),
        "sidecar_sha256": side_sha,
        "corroboration_rows": len(corr),
        "corroboration_sha256": corr_sha,
        "floorsheet_index_keys": len(fsidx),
        "floorsheet_index_sha256": fs_digests,
        "status_counts": counts,
        "sidecar_orphans_not_in_ledger": len(orphans),
        "admitted_records": 0,
        "production_eligible": False,
    }
    text = json.dumps(summary, indent=1, sort_keys=True)
    summary_text = text + "\n"
    overlay_path = Path(args.out)
    summary_path = Path(args.summary) if args.summary else None

    # Each file is atomically replaced. The completion manifest is published
    # last and binds the exact output bytes; consumers must verify it before use.
    atomic_write_text(overlay_path, overlay_text)
    if summary_path:
        atomic_write_text(summary_path, summary_text)
    manifest = {
        "kind": "a3_turnover_evidence_propagation_completion",
        "complete": True,
        "overlay_path": str(overlay_path),
        "overlay_sha256": hashlib.sha256(overlay_text.encode("utf-8")).hexdigest(),
        "summary_path": str(summary_path) if summary_path else None,
        "summary_sha256": (hashlib.sha256(summary_text.encode("utf-8")).hexdigest()
                           if summary_path else None),
        "admitted_records": 0,
        "production_eligible": False,
    }
    atomic_write_text(Path(str(overlay_path) + ".manifest.json"),
                      json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    print(text)
    return 0 if not orphans else 2


if __name__ == "__main__":
    sys.exit(main())
