#!/usr/bin/env python3
"""P272 — field-level adjudication ledger for the 1,352 P266 OHLCV
reconciliation conflicts (GitHub issue #24).

Joins every P266 OHLCV_RECONCILIATION_CONFLICT gap_id exactly once to:

- p240 register   : class + affected fields (recon v2 vs official control)
- p226 ledger     : mismatch_fields detail
- recon v2        : evidence/p213_reconstructed_ohlcv_v2/<date>.csv
                    (floorsheet-derived, merolagani_csv lineage)
- verified ctrl   : verified/ohlcv/daily/ohlcv_verified_{year}.csv
                    (chukul_history, A_VERIFIED_PENDING_RELEASE)
- identity master : evidence/p217_security_identity_master.csv
- srijan staging  : optional --archive-root .../data/staging/
                    srijan_nepse_data/daily/<year>/<date>.csv
                    (ShareSansar lineage — independent of chukul per P159)

Dispositions (issue #24 vocabulary, mutually exclusive):
  DUPLICATE_OR_MISSING_SOURCE_RECORD
  SOURCE_LINEAGE_NOT_INDEPENDENT
  DATE_OR_SYMBOL_KEY_MISMATCH
  RESOLVED_BY_EXISTING_VERIFIED_EVIDENCE
  CLOSE_SEMANTICS_UNRESOLVED
  VOLUME_OR_TURNOVER_CONFLICT
  CORPORATE_ACTION_OR_PRICE_BASIS_REVIEW
  SOURCE_VALUE_DIFFERENCE
  UNRESOLVED_INSUFFICIENT_EVIDENCE

Hard controls: no recollection, no interpolation, no winner selection,
no canonical admission. admitted_records=0, production_activation=false.

Usage:
  python3 tools/p272_ohlcv_conflict_adjudication.py run \
      --output-dir /path/to/new-versioned-output \\
      [--archive-root /path/to/Nepse-master-data]
  python3 tools/p272_ohlcv_conflict_adjudication.py validate
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
from contextvars import ContextVar
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-01"
P266_CSV = EV / f"p266_gap_inventory_2015_2016_{STAMP}.csv"
P240_CSV = EV / "p240_reconciliation_register.csv"
P226_CSV = EV / "p226_ohlcv_reconciliation.csv"
RECON_DIR = EV / "p213_reconstructed_ohlcv_v2"
CONTROL_DIR = ROOT / "verified" / "ohlcv" / "daily"
IDENTITY_CSV = EV / "p217_security_identity_master.csv"
P248_READINESS = EV / "p248_ca_adjustment_readiness.json"

OUT_CSV = EV / f"p272_ohlcv_conflict_adjudication_{STAMP}.csv"
OUT_JSON = EV / f"p272_ohlcv_conflict_adjudication_{STAMP}.json"
DOC = ROOT / "docs" / "P272_OHLCV_CONFLICT_ADJUDICATION.md"

DISPOSITIONS = [
    "DUPLICATE_OR_MISSING_SOURCE_RECORD",
    "SOURCE_LINEAGE_NOT_INDEPENDENT",
    "DATE_OR_SYMBOL_KEY_MISMATCH",
    "RESOLVED_BY_EXISTING_VERIFIED_EVIDENCE",
    "CLOSE_SEMANTICS_UNRESOLVED",
    "VOLUME_OR_TURNOVER_CONFLICT",
    "CORPORATE_ACTION_OR_PRICE_BASIS_REVIEW",
    "SOURCE_VALUE_DIFFERENCE",
    "UNRESOLVED_INSUFFICIENT_EVIDENCE",
]

# recon v2 column -> control/ledger field name
RECON_FIELD = {"first_rate": "open", "high": "high", "low": "low",
               "last_rate": "close", "volume": "volume"}
CONTROL_FIELD = {"open": "open", "high": "high", "low": "low",
                 "close": "close", "volume": "volume"}
SRIJAN_FIELD = {"open": "open", "high": "high", "low": "low",
                "close": "close", "volume": "volume"}

DEFAULT_ARCHIVE_ROOT = Path(
    "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# Bind the digest to the exact bytes parsed, rather than reopening a file
# to hash it after parsing. A run owns its manifest; no cross-run state.
_MANIFEST = ContextVar("p272_manifest", default=None)


def _source_text(path: Path, role: str):
    manifest = _MANIFEST.get()
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        entry = {"role": role, "path": str(path), "status": "MISSING",
                 "sha256": None, "bytes": None}
        raw = None
    else:
        entry = {"role": role, "path": str(path), "status": "PRESENT",
                 "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
    if manifest is not None:
        key = (role, str(path))
        if key in manifest and manifest[key] != entry:
            raise ValueError(f"source changed during run: {path}")
        manifest[key] = entry
    return None if raw is None else io.StringIO(raw.decode("utf-8"), newline="")


def _required_source(path, role):
    stream = _source_text(path, role)
    if stream is None:
        raise FileNotFoundError(path)
    return stream


def _manifest_payload(manifest):
    entries = sorted(manifest.values(), key=lambda e: (e["role"], e["path"]))
    # Absolute paths identify the actual input, but are not portable.
    digest = hashlib.sha256(json.dumps(entries, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()
    return {"entries": entries, "sha256": digest,
            "capture_timestamp_status": "NOT_ESTABLISHED_BY_FILE_HASH",
            "independent_lineage_verified": False}


def _row_source_refs(source_manifest, archive_root: Path, trade_date: str, source_root=None):
    """Return exact consumed-source manifest entries relevant to one gap row."""
    year = trade_date[:4]
    srijan_path = (archive_root / "data" / "staging" / "srijan_nepse_data"
                   / "daily" / year / f"{trade_date}.csv")
    expected = [
        ("inventory", P266_CSV),
        ("register", P240_CSV),
        ("mismatch", P226_CSV),
        ("identity", IDENTITY_CSV),
        ("reconstruction", RECON_DIR / f"{trade_date}.csv"),
        ("control", CONTROL_DIR / f"ohlcv_verified_{year}.csv"),
        ("secondary_annotation", srijan_path),
        ("ca_readiness", P248_READINESS),
    ]
    indexed = {(e["role"], e["path"]): e
               for e in source_manifest["entries"]}
    refs = []
    for role, path in expected:
        if source_root is not None and role != "secondary_annotation":
            path = source_root / path.relative_to(ROOT)
        entry = indexed.get((role, str(path)))
        if entry is None:
            entry = {"role": role, "path": str(path), "status": "NOT_READ",
                     "sha256": None, "bytes": None}
        refs.append(entry)
    return refs


def _num(v):
    """Decimal-normalized number or None."""
    if v is None or v == "":
        return None
    try:
        d = Decimal(str(v).replace(",", "").strip())
        return d if d.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def _eq(a, b) -> bool:
    da, db = _num(a), _num(b)
    if da is None or db is None:
        return False
    return da == db


def _load_p266() -> list[dict]:
    rows = []
    with _required_source(P266_CSV, "inventory") as fh:
        for r in csv.DictReader(fh):
            if r.get("category") == "OHLCV_RECONCILIATION_CONFLICT":
                rows.append(r)
    return rows


def _load_p240_p226():
    p240 = {}
    with _required_source(P240_CSV, "register") as fh:
        for r in csv.DictReader(fh):
            key = (r["symbol"], r["date"])
            if key in p240:
                raise ValueError(f"duplicate P240 key: {key}")
            p240[key] = r
    p226 = {}
    with _required_source(P226_CSV, "mismatch") as fh:
        for r in csv.DictReader(fh):
            key = (r["symbol"], r["date"])
            if key in p226:
                raise ValueError(f"duplicate P226 key: {key}")
            p226[key] = r.get("mismatch_fields", "")
    return p240, p226


def _load_identity() -> dict:
    out = {}
    stream = _source_text(IDENTITY_CSV, "identity")
    if stream is not None:
        with stream as fh:
            for r in csv.DictReader(fh):
                if r["symbol"] in out:
                    raise ValueError(f"duplicate identity: {r['symbol']}")
                out[r["symbol"]] = r
    return out


def _load_recon(dates: set[str]) -> dict:
    """(symbol,date) -> recon row dict; detects duplicate keys."""
    recon, dups = {}, set()
    for d in sorted(dates):
        p = RECON_DIR / f"{d}.csv"
        stream = _source_text(p, "reconstruction")
        if stream is None:
            continue
        with stream as fh:
            for r in csv.DictReader(fh):
                key = (r["symbol"], d)
                if key in recon:
                    dups.add(key)
                recon[key] = r
    return recon, dups


def _load_control(years: set[str]) -> tuple[dict, set]:
    ctrl, dups = {}, set()
    for y in sorted(years):
        p = CONTROL_DIR / f"ohlcv_verified_{y}.csv"
        stream = _source_text(p, "control")
        if stream is None:
            continue
        with stream as fh:
            for r in csv.DictReader(fh):
                key = (r["symbol"], r["trade_date"])
                if key in ctrl:
                    dups.add(key)
                ctrl[key] = r
    return ctrl, dups


def _load_srijan(archive_root: Path, dates: set[str]) -> dict:
    """Optional independent secondary source (ShareSansar lineage)."""
    out = {}
    base = archive_root / "data" / "staging" / "srijan_nepse_data" \
        / "daily"
    for d in sorted(dates):
        y = d[:4]
        p = base / y / f"{d}.csv"
        stream = _source_text(p, "secondary_annotation")
        if stream is None:
            continue
        with stream as fh:
            for r in csv.DictReader(fh):
                if r.get("date") == d:
                    key = (r["symbol"], d)
                    if key in out:
                        raise ValueError(f"duplicate secondary key: {key}")
                    out[key] = r
    return out


def _fields_for(p240_row: dict, p226_fields: str) -> list[str]:
    fs = set()
    for src in (p240_row.get("fields", "") if p240_row else "",
                p226_fields or ""):
        for f in src.split("|"):
            f = f.strip()
            if f:
                fs.add(f)
    return sorted(fs)


def _field_verdicts(fields, recon, ctrl, srijan):
    """Per-field compared values + agreement flags."""
    out = []
    for f in fields:
        rv = ctrl_v = sv = None
        if recon:
            rv = recon.get(next((k for k, v in RECON_FIELD.items()
                                 if v == f), ""), "")
        if ctrl:
            ctrl_v = ctrl.get(CONTROL_FIELD.get(f, f), "")
        if srijan:
            sv = srijan.get(SRIJAN_FIELD.get(f, f), "")
        if rv in (None, "") and ctrl_v in (None, ""):
            verdict = "BOTH_MISSING"
        elif rv in (None, ""):
            verdict = "MISSING_RECON"
        elif ctrl_v in (None, ""):
            verdict = "MISSING_CONTROL"
        elif _eq(rv, ctrl_v):
            verdict = "AGREES_ON_RECOMPUTE"
        else:
            verdict = "DIFFERS"
        # secondary consensus annotation (never a winner pick)
        consensus = ""
        if sv not in (None, ""):
            if _eq(sv, ctrl_v):
                consensus = "srijan_agrees_control"
            elif _eq(sv, rv):
                consensus = "srijan_agrees_recon"
            else:
                consensus = "srijan_differs_both"
        out.append({"field": f, "recon_value": rv,
                    "control_value": ctrl_v, "srijan_value": sv,
                    "verdict": verdict, "secondary_consensus": consensus})
    return out


def _disposition(key, gap, p240_row, fields, recon, ctrl, srijan,
                 recon_dups, ctrl_dups, identity, verdicts,
                 ca_readiness) -> tuple[str, str]:
    sym, date = key
    cls = (p240_row or {}).get("class", "")

    # 1. structural: missing or duplicated source records
    if key in recon_dups or key in ctrl_dups:
        return ("DUPLICATE_OR_MISSING_SOURCE_RECORD",
                "duplicate (symbol,date) key in source file(s)")
    if recon is None or ctrl is None:
        missing = "recon_v2" if recon is None else "verified_control"
        return ("DUPLICATE_OR_MISSING_SOURCE_RECORD",
                f"{missing} row absent for {sym} {date}")

    # 2. lineage independence: recon is floorsheet-derived
    #    (merolagani_csv); control is chukul_history. Same-lineage would
    #    mean the "conflict" is not independent evidence.
    recon_lin = recon.get("lineage", "")
    ctrl_lin = ctrl.get("source_id", "")
    if recon_lin and ctrl_lin and recon_lin == ctrl_lin:
        return ("SOURCE_LINEAGE_NOT_INDEPENDENT",
                f"both sides derive from {recon_lin}")

    # 3. key integrity: identity master + security_id agreement
    ident = identity.get(sym)
    if ident is None:
        return ("DATE_OR_SYMBOL_KEY_MISMATCH",
                f"symbol {sym} absent from p217 identity master")
    ctrl_sid = ctrl.get("security_id", "")
    if ctrl_sid and ident.get("security_id") \
            and ctrl_sid != ident["security_id"]:
        return ("DATE_OR_SYMBOL_KEY_MISMATCH",
                f"control security_id {ctrl_sid} != identity "
                f"{ident['security_id']} for {sym}")
    if recon.get("date") not in (None, "", date):
        return ("DATE_OR_SYMBOL_KEY_MISMATCH",
                f"recon row dated {recon.get('date')} != {date}")

    # 4. resolved by existing verified evidence: every flagged field
    #    already agrees on recompute (stale register entry), or a
    #    verified-tier value confirms control on all fields.
    differing = [v for v in verdicts if v["verdict"] == "DIFFERS"]
    if fields and len(verdicts) == len(fields) and all(
            v["verdict"] == "AGREES_ON_RECOMPUTE" for v in verdicts):
        return ("RESOLVED_BY_EXISTING_VERIFIED_EVIDENCE",
                "all flagged fields agree on recompute against the "
                "verified control; register conflict is stale")

    # 5/6. known semantics classes stay unresolved without official
    #      daily-summary control
    if cls == "close_semantics_difference":
        return ("CLOSE_SEMANTICS_UNRESOLVED",
                "recon close = last transaction vs control close "
                "semantics; no official daily-summary control for "
                "2015-2016")
    if cls == "volume_mismatch":
        return ("VOLUME_OR_TURNOVER_CONFLICT",
                "volume differs; floorsheet-derived volume vs "
                "chukul-reported volume, no independent adjudicator")

    # 7. corporate action / price basis
    basis = {ctrl.get("price_basis", ""), recon.get("price_basis", "")}
    basis.discard("")
    if len(basis) > 1 or (basis and "raw" not in basis):
        return ("CORPORATE_ACTION_OR_PRICE_BASIS_REVIEW",
                f"price_basis mismatch {sorted(basis)}; CA readiness "
                f"{ca_readiness}")

    # 8. genuine source value difference
    if differing:
        return ("SOURCE_VALUE_DIFFERENCE",
                f"{len(differing)} field(s) differ between "
                "floorsheet-derived recon and verified chukul control")

    # 9. fallback — never guess
    return ("UNRESOLVED_INSUFFICIENT_EVIDENCE",
            "cannot classify from committed evidence")


def cmd_run(args) -> int:
    manifest = {}
    token = _MANIFEST.set(manifest)
    try:
        return _run(args, manifest)
    finally:
        _MANIFEST.reset(token)


def _run(args, manifest) -> int:
    archive_root = Path(args.archive_root).resolve()
    gaps = _load_p266()
    assert len(gaps) == 1352, f"expected 1352, got {len(gaps)}"
    gap_ids = [g["gap_id"] for g in gaps]
    assert len(set(gap_ids)) == 1352, "duplicate gap_id in inventory"

    keys = {(g["symbol"], g["trade_date"]): g for g in gaps}
    dates = {g["trade_date"] for g in gaps}
    years = {d[:4] for d in dates}

    p240, p226 = _load_p240_p226()
    identity = _load_identity()
    recon, recon_dups = _load_recon(dates)
    ctrl, ctrl_dups = _load_control(years)
    srijan = _load_srijan(archive_root, dates)

    ca = {}
    stream = _source_text(P248_READINESS, "ca_readiness")
    if stream is not None:
        with stream:
            ca = json.load(stream)
    ca_readiness = ca.get("readiness", "UNKNOWN")

    source_manifest = _manifest_payload(manifest)
    input_hashes = {entry["role"]: entry["sha256"]
                    for entry in source_manifest["entries"]
                    if entry["role"] in {"inventory", "register", "mismatch", "identity"}}

    rows = []
    for g in gaps:
        key = (g["symbol"], g["trade_date"])
        p240_row = p240.get(key)
        p226_fields = p226.get(key, "")
        fields = _fields_for(p240_row, p226_fields)
        rc = recon.get(key)
        ct = ctrl.get(key)
        sr = srijan.get(key)
        verdicts = _field_verdicts(fields, rc, ct, sr)
        disp, reason = _disposition(
            key, g, p240_row, fields, rc, ct, sr,
            recon_dups, ctrl_dups, identity, verdicts, ca_readiness)
        rows.append({
            "gap_id": g["gap_id"],
            "trade_date": g["trade_date"],
            "symbol": g["symbol"],
            "security_id": (identity.get(g["symbol"], {})
                            .get("security_id", "")),
            "conflict_class": (p240_row or {}).get("class", ""),
            "fields": "|".join(fields),
            "recon_source": rc.get("source", "") if rc else "",
            "recon_lineage": rc.get("lineage", "") if rc else "",
            "recon_ordering": rc.get("ordering", "") if rc else "",
            "control_source_id": ct.get("source_id", "") if ct else "",
            "control_tier": ct.get("tier", "") if ct else "",
            "control_provenance_ref":
                ct.get("provenance_ref", "") if ct else "",
            "p240_evidence": P240_CSV.name,
            "p226_evidence": P226_CSV.name,
            "recon_evidence": f"p213_reconstructed_ohlcv_v2/"
                              f"{g['trade_date']}.csv",
            "control_evidence": f"verified/ohlcv/daily/"
                                f"ohlcv_verified_{g['trade_date'][:4]}.csv",
            "srijan_present": bool(sr),
            "source_manifest_sha256": source_manifest["sha256"],
            "source_manifest_refs": _row_source_refs(
                source_manifest, archive_root, g["trade_date"]),
            "field_verdicts": verdicts,
            "disposition": disp,
            "reason": reason,
            "ca_readiness": ca_readiness,
            "p269_disposition": "",   # filled by compare step if present
            "admitted_records": 0,
        })

    counts = Counter(r["disposition"] for r in rows)
    assert sum(counts.values()) == 1352
    unknown = set(counts) - set(DISPOSITIONS)
    assert not unknown, f"undocumented dispositions: {unknown}"

    fields_out = ["gap_id", "trade_date", "symbol", "security_id",
                  "conflict_class", "fields", "recon_source",
                  "recon_lineage", "recon_ordering", "control_source_id",
                  "control_tier", "control_provenance_ref",
                  "p240_evidence", "p226_evidence", "recon_evidence",
                  "control_evidence", "srijan_present",
                  "source_manifest_sha256", "source_manifest_refs",
                  "field_verdicts", "disposition", "reason",
                  "ca_readiness", "p269_disposition", "admitted_records"]
    # Keep the historical outputs immutable; new run is explicitly versioned.
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_csv = out_dir / OUT_CSV.name
    out_json = out_dir / OUT_JSON.name
    doc = out_dir / DOC.name
    if any(p.resolve() in {OUT_CSV.resolve(), OUT_JSON.resolve(), DOC.resolve()}
           for p in (out_csv, out_json, doc)):
        raise ValueError("output directory must not overwrite original evidence")
    if any(p.exists() for p in (out_csv, out_json, doc, out_dir / "completion.json")):
        raise FileExistsError("versioned output already exists")
    with out_csv.open("x", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields_out)
        w.writeheader()
        for r in rows:
            w.writerow({**r,
                         "field_verdicts": json.dumps(
                             r["field_verdicts"], sort_keys=True),
                         "source_manifest_refs": json.dumps(
                             r["source_manifest_refs"], sort_keys=True)})

    # high-priority clusters for later evidence recovery
    by_class = Counter(r["conflict_class"] for r in rows)
    by_date = Counter(r["trade_date"] for r in rows).most_common(15)
    by_symbol = Counter(r["symbol"] for r in rows).most_common(15)
    unresolved = [r["gap_id"] for r in rows
                  if r["disposition"] == "UNRESOLVED_INSUFFICIENT_EVIDENCE"]

    summary = {
        "artifact": "p272_ohlcv_conflict_adjudication",
        "generated_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc
        ).isoformat(timespec="seconds"),
        "command": " ".join(sys.argv),
        "python_version": sys.version.split()[0],
        "archive_root": str(archive_root),
        "source_root": str(ROOT),
        "input_hashes_sha256": input_hashes,
        "consumed_source_manifest": source_manifest,
        "totals": {
            "gap_rows": len(rows),
            "unique_gap_ids": len({r["gap_id"] for r in rows}),
            "by_disposition": dict(sorted(counts.items())),
            "by_conflict_class": dict(sorted(by_class.items())),
            "srijan_present_rows": sum(
                1 for r in rows if r["srijan_present"]),
            "field_verdict_counts": dict(sorted(Counter(
                v["verdict"] for r in rows
                for v in r["field_verdicts"]).items())),
        },
        "high_priority_clusters": {
            "top_dates": by_date, "top_symbols": by_symbol,
            "unresolved_insufficient": unresolved[:50],
        },
        "constraints": [
            "no source auto-selected; no values interpolated or "
            "fabricated",
            "secondary (srijan/ShareSansar) consensus recorded as "
            "annotation only — never independent verification",
            "same-lineage mirrors are not independent corroboration",
            "CA readiness NOT_READY (P248): all adjustments HOLD",
            "unresolved rows remain unresolved; missing evidence is "
            "not neutral",
        ],
        "admitted_records": 0,
        "production_activation": False,
    }
    out_json.write_text(json.dumps(
        {"summary": summary, "rows": [
            {k: v for k, v in r.items()} for r in rows]},
        indent=1, sort_keys=True) + "\n")

    # doc
    doc_lines = [
        "# P272 — OHLCV Reconciliation Conflict Adjudication",
        "", f"Generated: {summary['generated_at']}", "",
        "Issue #24 scope: all 1,352 P266 `OHLCV_RECONCILIATION_CONFLICT`"
        " gap IDs, joined exactly once to committed P240/P226/P213/"
        "verified-control/identity evidence plus optional srijan"
        " staging secondary source.", "",
        "## Disposition counts (sum = 1,352)", "",
        "| Disposition | Rows |", "|---|---|"]
    for d in DISPOSITIONS:
        doc_lines.append(f"| {d} | {counts.get(d, 0)} |")
    doc_lines += [
        "", "## Conflict classes", "",
        "| Class | Rows |", "|---|---|"]
    for c, n in sorted(by_class.items()):
        doc_lines.append(f"| {c} | {n} |")
    doc_lines += [
        "", "## High-priority clusters (top dates/symbols)", "",
        "- top dates: " + ", ".join(f"{d}({n})" for d, n in by_date[:10]),
        "- top symbols: " + ", ".join(f"{s}({n})" for s, n in
                                    by_symbol[:10]),
        "", "## Inputs (SHA-256)", ""]
    for k, v in input_hashes.items():
        doc_lines.append(f"- `{k}`: `{v or 'MISSING'}`")
    doc_lines += [
        "", "## Constraints", ""]
    doc_lines += [f"- {c}" for c in summary["constraints"]]
    doc_lines += ["", f"`admitted_records=0`; "
                  "`production_activation=false`.", ""]
    doc.write_text("\n".join(doc_lines))
    # Publish completion last; incomplete or mixed generations fail validation.
    with (out_dir / "completion.json").open("x") as fh:
        json.dump({p.name: _sha256(p) for p in (out_csv, out_json, doc)}, fh, sort_keys=True)

    print(f"wrote {OUT_CSV.name} ({len(rows)} rows), "
          f"{OUT_JSON.name}, {DOC.name}")
    for d in DISPOSITIONS:
        if counts.get(d):
            print(f"  {d}: {counts[d]}")
    return 0


def _validate_generation(directory):
    files = [directory / name for name in (OUT_CSV.name, OUT_JSON.name, DOC.name)]
    completion = json.loads((directory / "completion.json").read_text())
    if completion != {p.name: _sha256(p) for p in files}:
        raise ValueError("completion digest mismatch")
    package = json.loads(files[1].read_text())
    summary = package["summary"]
    if summary["admitted_records"] != 0 or summary["production_activation"] is not False:
        raise ValueError("unsafe generation status")
    manifest = summary["consumed_source_manifest"]
    entries = manifest["entries"]
    indexed = {}
    for entry in entries:
        key = (entry["role"], entry["path"])
        if key in indexed or not all(isinstance(v, str) and v for v in key):
            raise ValueError("duplicate or invalid manifest key")
        digest, size = entry["sha256"], entry["bytes"]
        if entry["status"] == "PRESENT":
            if (not isinstance(digest, str) or len(digest) != 64 or
                    any(c not in "0123456789abcdef" for c in digest) or
                    type(size) is not int or size < 0):
                raise ValueError("invalid source digest or byte size")
        elif entry["status"] != "MISSING" or digest is not None or size is not None:
            raise ValueError("invalid missing source")
        indexed[key] = entry
    if manifest != _manifest_payload(indexed):
        raise ValueError("manifest digest or metadata mismatch")
    return manifest, Path(summary["archive_root"]), Path(summary["source_root"]), package["rows"]


def cmd_validate(args) -> int:
    """Deterministic validation of the emitted ledger."""
    problems = []
    versioned = getattr(args, "output_dir", None)
    output = Path(versioned) / OUT_CSV.name if versioned else OUT_CSV
    manifest = None
    if versioned:
        try:
            manifest, archive_root, source_root, json_rows = _validate_generation(Path(versioned))
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            print(f"FAIL: invalid versioned generation: {exc}", file=sys.stderr)
            return 1
    if not output.is_file():
        print("missing output CSV", file=sys.stderr)
        return 2
    with output.open(newline="") as fh:
        rows = list(csv.DictReader(fh))
    if manifest is not None:
        # CSV serialization must match every JSON field, not only provenance.
        expected_rows = [{k: (json.dumps(v, sort_keys=True) if k in
                         {"field_verdicts", "source_manifest_refs"} else
                         "" if v is None else str(v))
                          for k, v in row.items()} for row in json_rows]
        if rows != expected_rows:
            problems.append("CSV and JSON rows disagree")
    if len(rows) != 1352:
        problems.append(f"row count {len(rows)} != 1352")
    ids = [r["gap_id"] for r in rows]
    if len(set(ids)) != len(ids):
        problems.append("duplicate gap_id")
    bad = [r["gap_id"] for r in rows
           if r["disposition"] not in DISPOSITIONS]
    if bad:
        problems.append(f"undocumented dispositions: {bad[:5]}")
    if any(r["admitted_records"] != "0" for r in rows):
        problems.append("nonzero admitted_records")
    # every row must carry evidence refs + a reason
    for r in rows:
        if manifest is not None:
            try:
                refs = json.loads(r["source_manifest_refs"])
                if r["source_manifest_sha256"] != manifest["sha256"]:
                    raise ValueError("row digest mismatch")
                expected = _row_source_refs(manifest, archive_root, r["trade_date"],
                                            source_root=source_root)
                if refs != expected or any(e["status"] == "NOT_READ" for e in expected):
                    raise ValueError("row references mismatch")
            except (KeyError, TypeError, ValueError):
                problems.append(f"invalid source manifest binding: {r['gap_id']}")
        if not r.get("reason"):
            problems.append(f"missing reason: {r['gap_id']}")
        if not (r.get("p240_evidence") and r.get("recon_evidence")
                and r.get("control_evidence")):
            problems.append(f"missing evidence refs: {r['gap_id']}")
    if problems:
        for p in problems[:20]:
            print("FAIL:", p)
        return 1
    if not versioned:
        print("LEGACY: structural validation only; no source manifest attestation")
    print(f"OK: {len(rows)} rows, all dispositions documented, "
          "admitted_records=0")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("run")
    pr.add_argument("--archive-root", default=str(DEFAULT_ARCHIVE_ROOT))
    pr.add_argument("--output-dir", required=True,
                    help="new directory for versioned outputs; originals preserved")
    pr.set_defaults(fn=cmd_run)
    pv = sub.add_parser("validate")
    pv.add_argument("--output-dir", help="validate versioned output instead of original")
    pv.set_defaults(fn=cmd_validate)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
