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
import os
import shutil
import tempfile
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
MANIFEST_NAME = "p272_ohlcv_conflict_adjudication.manifest.json"
REQUIRED_VERSIONED_SOURCE_ROLES = ("inventory", "register", "mismatch")
VERSIONED_OUTPUT_COLUMNS = (
    "gap_id", "trade_date", "symbol", "security_id", "conflict_class",
    "fields", "recon_source", "recon_lineage", "recon_ordering",
    "control_source_id", "control_tier", "control_provenance_ref",
    "p240_evidence", "p226_evidence", "recon_evidence", "control_evidence",
    "srijan_present", "source_manifest_sha256", "source_manifest_refs",
    "field_verdicts", "disposition", "reason", "ca_readiness",
    "p269_disposition", "admitted_records",
)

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


def _row_source_refs(source_manifest, archive_root: Path, trade_date: str):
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
    indexed = {}
    for entry in source_manifest["entries"]:
        if (isinstance(entry, dict)
                and isinstance(entry.get("role"), str) and entry["role"].strip()
                and isinstance(entry.get("path"), str) and entry["path"].strip()):
            indexed[(entry["role"], entry["path"])] = entry
    refs = []
    for role, path in expected:
        entry = indexed.get((role, str(path)))
        if entry is None:
            raise ValueError(
                f"consumed-source manifest missing expected entry: {role} {path}"
            )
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
        elif _num(rv) is None or _num(ctrl_v) is None:
            verdict = "INVALID_NUMERIC_EVIDENCE"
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
            elif _num(sv) is None:
                consensus = "srijan_unusable"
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
    invalid_numeric = [v for v in verdicts
                       if v["verdict"] == "INVALID_NUMERIC_EVIDENCE"]
    if invalid_numeric:
        return ("UNRESOLVED_INSUFFICIENT_EVIDENCE",
                f"{len(invalid_numeric)} field(s) contain non-numeric or "
                "non-finite evidence; raw values retained but unusable")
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


def _expected_refs_from_manifest(source_manifest, archive_root: Path,
                                trade_date: str):
    """Build expected row refs from the run manifest, preserving MISSING hashes."""
    return _row_source_refs(source_manifest, archive_root, trade_date)


def _safe_output_dir(output_dir: Path, archive_root: Path) -> Path:
    """Require a fresh output directory outside both source repositories."""
    out_dir = Path(output_dir).expanduser().resolve()
    protected_roots = [ROOT.resolve(), Path(archive_root).expanduser().resolve()]
    for protected_root in protected_roots:
        if out_dir == protected_root or protected_root in out_dir.parents:
            raise ValueError(
                f"versioned output must be outside source/archive roots: {protected_root}"
            )
    if out_dir.exists():
        raise FileExistsError("versioned output directory already exists")
    return out_dir


def _publish_versioned_output(out_dir: Path, fields_out: list, rows: list,
                              summary: dict, doc_lines: list) -> None:
    """Publish a complete versioned run with one atomic directory rename."""
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise FileExistsError(f"versioned output directory already exists: {out_dir}")
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    protected = {OUT_CSV.resolve(), OUT_JSON.resolve(), DOC.resolve()}
    final_paths = { (out_dir / name).resolve()
                    for name in (OUT_CSV.name, OUT_JSON.name, DOC.name) }
    if final_paths & protected:
        raise ValueError("output directory must not overwrite original evidence")

    temp_dir = Path(tempfile.mkdtemp(
        prefix=f".{out_dir.name}.tmp-", dir=str(out_dir.parent)))
    try:
        csv_path = temp_dir / OUT_CSV.name
        json_path = temp_dir / OUT_JSON.name
        doc_path = temp_dir / DOC.name
        with csv_path.open("x", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fields_out)
            writer.writeheader()
            for row in rows:
                writer.writerow({
                    **row,
                    "field_verdicts": json.dumps(row["field_verdicts"],
                                                  sort_keys=True),
                    "source_manifest_refs": json.dumps(
                        row["source_manifest_refs"], sort_keys=True),
                })
        json_path.write_text(json.dumps(
            {"summary": summary, "rows": rows}, indent=1, sort_keys=True) + "\n",
            encoding="utf-8")
        doc_path.write_text("\n".join(doc_lines), encoding="utf-8")

        outputs = {}
        for key, path in (("csv", csv_path), ("json", json_path), ("doc", doc_path)):
            outputs[key] = {
                "path": path.name,
                "sha256": _sha256(path),
                "bytes": path.stat().st_size,
            }
        completion = {
            "artifact": "p272_ohlcv_conflict_adjudication",
            "manifest_version": 1,
            "complete": True,
            "run_id": summary["generated_at"],
            "source_manifest_sha256": summary["consumed_source_manifest"]["sha256"],
            "outputs": outputs,
            "admitted_records": 0,
            "production_activation": False,
        }
        (temp_dir / MANIFEST_NAME).write_text(
            json.dumps(completion, indent=1, sort_keys=True) + "\n",
            encoding="utf-8")
        # The manifest is written last; the directory becomes visible only
        # after every output and its hashes are complete.
        os.replace(temp_dir, out_dir)
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise


def _validate_versioned_output(out_dir: Path, csv_rows: list, csv_fieldnames: list | None = None) -> list[str]:
    """Verify completion, exact output bytes, source manifest, and row references."""
    problems = []
    out_dir = Path(out_dir)
    manifest_path = out_dir / MANIFEST_NAME
    if not manifest_path.is_file():
        return ["missing completion manifest (generation is incomplete)"]
    try:
        completion = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return ["invalid completion manifest"]
    if not isinstance(completion, dict):
        return ["completion manifest must be a JSON object"]
    if completion.get("complete") is not True:
        problems.append("completion manifest is not marked complete")
    if completion.get("artifact") != "p272_ohlcv_conflict_adjudication":
        problems.append("wrong completion manifest artifact")
    version = completion.get("manifest_version")
    if type(version) is not int or version != 1:
        problems.append("unsupported completion manifest version (exact integer 1 required)")
    admitted = completion.get("admitted_records")
    if type(admitted) is not int or admitted != 0 or completion.get("production_activation") is not False:
        problems.append("completion manifest has unsafe admission/activation values (exact integer zero required)")

    expected_files = {
        "csv": OUT_CSV.name,
        "json": OUT_JSON.name,
        "doc": DOC.name,
    }
    outputs = completion.get("outputs")
    if not isinstance(outputs, dict):
        return problems + ["completion manifest missing outputs map"]
    for key, expected_name in expected_files.items():
        entry = outputs.get(key)
        if not isinstance(entry, dict) or entry.get("path") != expected_name:
            problems.append(f"invalid {key} output manifest entry")
            continue
        path = out_dir / expected_name
        if not path.is_file():
            problems.append(f"missing versioned {key} output")
            continue
        output_bytes = entry.get("bytes")
        if type(output_bytes) is not int or output_bytes < 0:
            problems.append(f"invalid {key} output byte count (exact nonnegative integer required)")
        elif output_bytes != path.stat().st_size:
            problems.append(f"{key} output byte-size mismatch")
        if entry.get("sha256") != _sha256(path):
            problems.append(f"{key} output SHA-256 mismatch")

    json_path = out_dir / OUT_JSON.name
    if not json_path.is_file():
        return problems
    try:
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        summary = payload["summary"]
        json_rows = payload["rows"]
        source_manifest = summary["consumed_source_manifest"]
    except (OSError, ValueError, KeyError, TypeError):
        return problems + ["invalid versioned summary JSON"]
    if not isinstance(source_manifest, dict) or not isinstance(source_manifest.get("entries"), list):
        return problems + ["invalid consumed-source manifest"]
    if (not isinstance(summary, dict)
            or type(summary.get("admitted_records")) is not int
            or summary.get("admitted_records") != 0
            or summary.get("production_activation") is not False):
        problems.append("versioned summary has unsafe admission/activation values (exact integer zero and literal false required)")
    json_rows = payload.get("rows")
    if not isinstance(json_rows, list):
        return problems + ["versioned JSON rows are not a list"]
    if csv_fieldnames is None:
        csv_fieldnames = list(csv_rows[0]) if csv_rows else []
    expected_columns = set(VERSIONED_OUTPUT_COLUMNS)
    if (not isinstance(csv_fieldnames, list)
            or len(csv_fieldnames) != len(set(csv_fieldnames))
            or tuple(csv_fieldnames) != VERSIONED_OUTPUT_COLUMNS):
        problems.append("CSV header does not match the complete versioned output column set; required versioned output schema is fixed")
    for index, json_row in enumerate(json_rows):
        if not isinstance(json_row, dict):
            problems.append(f"versioned JSON row {index} is not an object")
        elif set(json_row) != expected_columns:
            problems.append(
                f"versioned JSON row {index} does not match the required output schema")
    for index, csv_row in enumerate(csv_rows):
        if not isinstance(csv_row, dict) or set(csv_row) != expected_columns:
            problems.append(
                f"versioned CSV row {index} does not match the required output schema")
    manifest_entries = source_manifest["entries"]
    manifest_map = {}
    for entry in manifest_entries:
        if (not isinstance(entry, dict)
                or not isinstance(entry.get("role"), str) or not entry["role"].strip()
                or not isinstance(entry.get("path"), str) or not entry["path"].strip()):
            problems.append("malformed consumed-source manifest entry: role/path must be nonempty strings")
            continue
        key = (entry["role"], entry["path"])
        if key in manifest_map:
            problems.append(f"duplicate consumed-source manifest entry: {key}")
        manifest_map[key] = entry
        if entry.get("status") == "PRESENT":
            digest = entry.get("sha256")
            if (not isinstance(digest, str) or len(digest) != 64
                    or any(ch not in "0123456789abcdef" for ch in digest)
                    or type(entry.get("bytes")) is not int
                    or entry.get("bytes") < 0):
                problems.append(f"invalid PRESENT source manifest entry: {key}")
        elif entry.get("status") == "MISSING":
            if entry.get("sha256") is not None or entry.get("bytes") is not None:
                problems.append(f"MISSING source entry must have null hash/bytes: {key}")
        else:
            problems.append(f"unsupported source manifest status: {key}")
    for role in REQUIRED_VERSIONED_SOURCE_ROLES:
        role_entries = [entry for (entry_role, _), entry in manifest_map.items()
                        if entry_role == role]
        if (len(role_entries) != 1
                or role_entries[0].get("status") != "PRESENT"):
            problems.append(
                f"required producer source role must have exactly one PRESENT entry: {role}"
            )
    recomputed = _manifest_payload(manifest_map)
    if recomputed != source_manifest:
        problems.append("consumed-source manifest digest/content mismatch")
    if completion.get("source_manifest_sha256") != source_manifest.get("sha256"):
        problems.append("completion manifest source digest mismatch")
    run_id = completion.get("run_id")
    generated_at = summary.get("generated_at")
    if (not isinstance(run_id, str) or not run_id.strip()
            or not isinstance(generated_at, str) or not generated_at.strip()
            or run_id != generated_at):
        problems.append("completion manifest run id must be nonempty and match summary generated_at")
    if len(json_rows) != len(csv_rows):
        problems.append("CSV/JSON row count mismatch")
    json_ids = []
    for index, row in enumerate(json_rows):
        if not isinstance(row, dict):
            problems.append("versioned JSON contains non-object rows")
            continue
        gap_id = row.get("gap_id")
        if not isinstance(gap_id, str) or not gap_id.strip():
            problems.append(f"versioned JSON row {index} has invalid gap_id (nonempty string required)")
            continue
        json_ids.append(gap_id)
    if len(json_ids) == len(json_rows) and len(set(json_ids)) != len(json_ids):
        problems.append("duplicate gap_id in versioned JSON")
    json_by_id = {row["gap_id"]: row for row in json_rows
                  if isinstance(row, dict) and isinstance(row.get("gap_id"), str)}
    archive_root_value = summary.get("archive_root")
    if not isinstance(archive_root_value, str) or not archive_root_value.strip():
        problems.append("versioned summary archive_root must be a nonempty string")
        return problems
    archive_root = Path(archive_root_value)
    for row in csv_rows:
        gap_id = row.get("gap_id", "")
        json_row = json_by_id.get(gap_id)
        if json_row is None:
            problems.append(f"CSV row missing from JSON payload: {gap_id}")
            continue
        if row.get("source_manifest_sha256") != source_manifest.get("sha256"):
            problems.append(f"row source manifest digest mismatch: {gap_id}")
        if json_row.get("source_manifest_sha256") != source_manifest.get("sha256"):
            problems.append(f"JSON row source manifest digest mismatch: {gap_id}")
        try:
            refs = json.loads(row.get("source_manifest_refs", ""))
        except (TypeError, ValueError, json.JSONDecodeError):
            problems.append(f"invalid row source refs: {gap_id}")
            continue
        if refs != json_row.get("source_manifest_refs"):
            problems.append(f"CSV/JSON source refs mismatch: {gap_id}")
        try:
            expected_refs = _expected_refs_from_manifest(
                source_manifest, archive_root, row.get("trade_date", ""))
        except ValueError:
            problems.append(f"consumed-source manifest is incomplete for row: {gap_id}")
            continue
        if refs != expected_refs:
            problems.append(f"row source refs do not match manifest: {gap_id}")
        # Compare every semantic CSV field with its JSON counterpart. Decode
        # the two JSON-encoded columns and normalize the CSV boolean/integer
        # scalars before comparison; provenance-only parity is insufficient.
        csv_semantic = {}
        malformed_semantic = False
        for field, value in row.items():
            if field in {"source_manifest_refs", "field_verdicts"}:
                try:
                    csv_semantic[field] = json.loads(value)
                except (TypeError, ValueError, json.JSONDecodeError):
                    malformed_semantic = True
                    break
            elif field == "srijan_present":
                if value not in {"True", "False"}:
                    malformed_semantic = True
                    break
                csv_semantic[field] = value == "True"
            elif field == "admitted_records":
                if (not isinstance(value, str) or not value.isascii()
                        or not value.isdecimal()):
                    malformed_semantic = True
                    break
                try:
                    csv_semantic[field] = int(value)
                except ValueError:
                    malformed_semantic = True
                    break
            else:
                csv_semantic[field] = value
        if malformed_semantic or any(
                csv_semantic.get(field) != json_row.get(field)
                for field in row):
            problems.append(f"CSV/JSON semantic row mismatch: {gap_id}")
    return problems


def cmd_run(args) -> int:
    manifest = {}
    token = _MANIFEST.set(manifest)
    try:
        return _run(args, manifest)
    finally:
        _MANIFEST.reset(token)


def _run(args, manifest) -> int:
    archive_root = Path(args.archive_root)
    gaps = _load_p266()
    if len(gaps) != 1352:
        raise ValueError(f"expected exactly 1352 inventory rows, got {len(gaps)}")
    gap_ids = [g.get("gap_id") for g in gaps]
    if any(not isinstance(gap_id, str) or not gap_id.strip() for gap_id in gap_ids):
        raise ValueError("inventory contains invalid gap_id; nonempty strings required")
    if len(set(gap_ids)) != 1352:
        raise ValueError("duplicate gap_id in inventory")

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
    if len(rows) != 1352 or sum(counts.values()) != 1352:
        raise ValueError(f"adjudication row count must be 1352, got {len(rows)}")
    unknown = set(counts) - set(DISPOSITIONS)
    if unknown:
        raise ValueError(f"undocumented dispositions: {sorted(unknown)}")

    fields_out = ["gap_id", "trade_date", "symbol", "security_id",
                  "conflict_class", "fields", "recon_source",
                  "recon_lineage", "recon_ordering", "control_source_id",
                  "control_tier", "control_provenance_ref",
                  "p240_evidence", "p226_evidence", "recon_evidence",
                  "control_evidence", "srijan_present",
                  "source_manifest_sha256", "source_manifest_refs",
                  "field_verdicts", "disposition", "reason",
                  "ca_readiness", "p269_disposition", "admitted_records"]
    # The final directory is published only after all outputs and the
    # completion manifest have been written to a temporary sibling directory.
    out_dir = _safe_output_dir(args.output_dir, archive_root)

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
    doc_lines += [
        "",
        "Versioned output is atomically published with a completion manifest "
        "binding the CSV, JSON, report, and consumed-source manifest.",
        "Validate the completed run with "
        "`python3 tools/p272_ohlcv_conflict_adjudication.py validate "
        "--output-dir <versioned-dir>`.",
        "",
        f"`admitted_records=0`; `production_activation=false`.",
        "",
    ]
    _publish_versioned_output(out_dir, fields_out, rows, summary,
                              doc_lines)

    print(f"wrote {OUT_CSV.name} ({len(rows)} rows), "
          f"{OUT_JSON.name}, {DOC.name}, {MANIFEST_NAME}")
    for d in DISPOSITIONS:
        if counts.get(d):
            print(f"  {d}: {counts[d]}")
    return 0


def cmd_validate(args) -> int:
    """Validate legacy evidence or a complete manifest-bound versioned run."""
    problems = []
    if args.output_dir is not None and (
            not isinstance(args.output_dir, str) or not args.output_dir.strip()):
        print("empty --output-dir is invalid for versioned validation", file=sys.stderr)
        return 2
    versioned = args.output_dir is not None
    out_dir = Path(args.output_dir) if versioned else None
    output = out_dir / OUT_CSV.name if versioned else OUT_CSV
    if not output.is_file():
        print("missing output CSV", file=sys.stderr)
        return 2
    with output.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        csv_fieldnames = reader.fieldnames
        rows = list(reader)
    if len(rows) != 1352:
        problems.append(f"row count {len(rows)} != 1352")
    ids = [r.get("gap_id", "") for r in rows]
    if len(set(ids)) != len(ids):
        problems.append("duplicate gap_id")
    bad = [r.get("gap_id", "") for r in rows
           if r.get("disposition") not in DISPOSITIONS]
    if bad:
        problems.append(f"undocumented dispositions: {bad[:5]}")
    if any(r.get("admitted_records") != "0" for r in rows):
        problems.append("nonzero admitted_records")
    for row in rows:
        if not row.get("reason"):
            problems.append(f"missing reason: {row.get('gap_id', '')}")
        if not (row.get("p240_evidence") and row.get("recon_evidence")
                and row.get("control_evidence")):
            problems.append(f"missing evidence refs: {row.get('gap_id', '')}")
    # Historical default validation remains compatible with the preserved CSV,
    # which predates the consumed-source manifest columns. New provenance checks
    # apply only when an explicit versioned output directory is selected.
    if versioned:
        problems.extend(_validate_versioned_output(out_dir, rows, csv_fieldnames))
    if problems:
        for problem in problems[:20]:
            print("FAIL:", problem)
        return 1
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
