#!/usr/bin/env python3
"""P309 research-only exact-key OHLCV staging.

The tool is deliberately fail-closed. It verifies the committed disposition,
P306/P307 evidence, P309 raw-tape hashes and pinned P213 source files before
creating derived copies. It never writes to source data or admits records.
"""
from __future__ import annotations

import argparse
import csv
import ctypes
import ctypes.util
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
DISPOSITION = EV / "p309_exact_key_candidate_disposition_2026-12-17.csv"
RESULTS = EV / "p309_targeted_reconciliation_results_2026-12-17.json"
P306_CSV = EV / "p306_consensus_review_package_2026-12-01.csv"
P307_AUDIT = EV / "p307_consensus_candidate_audit_2026-12-01.csv"
P307_LEDGER = EV / "p307_ohlcv_adjudication_reconciliation_2026-12-01.csv"
P272_CSV = EV / "p272_ohlcv_conflict_adjudication_2026-12-01.csv"
P301_CSV = EV / "p301_ohlcv_conflict_adjudication_2026-12-01.csv"
RECON_DIR = EV / "p213_reconstructed_ohlcv_v2"
DEFAULT_OUT = ROOT / "data/staging/p309_exact_key_corrections_2026-12-17"
MANIFEST_NAME = "p309_staging_manifest.json"
STAMP = "2026-12-17"

# Git blob SHA-1 pins bind the exact committed bytes of every evidence input.
# The P309 JSON additionally carries SHA-256 pins for the five raw floorsheet
# tapes. These pins are independent of the mutable staging manifest.
EVIDENCE_BLOB_PINS = {
    "disposition": "2d5f42a45c98c6f5a94c9b0a6b532a5448ead519",
    "results": "35de307468a4734aaeab3f1aae8f33ccd9f6ea0a",
    "p306": "1130b8ac079c5f700b43999158d3f746afdfa5ae",
    "p307_audit": "ae2d51d325640a11e7b3c4b6acf9e0f6f9756a86",
    "p307_ledger": "40513cad276d82204f9e692b6655b4afcf70fe30",
    "p272": "87932675ef298cfe299f4ab5496bc9d3ed7d4049",
    "p301": "f5c54e3410a342dbaf6e354031a0875bda2f1ca5",
}
P213_BLOB_PINS = {
    "2015-08-06": "7c441f0f6499b05f9ebe4085708234a21be43e67",
    "2015-11-29": "dd8beb544fd6a3cca9175b303f12182c7c6bf4e6",
    "2016-06-09": "481e6abb25a05cdf8877000e3eeed4b02af5c752",
    "2016-07-04": "ea398449319b6b768b4b6d16d585b951a72ef68b",
    "2016-07-25": "32db532c711e4980b65b8cdbe2530752d86d9e9c",
}
EXPECTED_KEYS = {
    ("2015-08-06", "KMCDB", "volume"): "P266-OHV-2015-08-06-KMCDB",
    ("2015-08-06", "SHPC", "volume"): "P266-OHV-2015-08-06-SHPC",
    ("2015-11-29", "NMB", "low"): "P266-OHV-2015-11-29-NMB",
    ("2016-06-09", "NBL", "volume"): "P266-OHV-2016-06-09-NBL",
    ("2016-07-04", "NMB", "low"): "P266-OHV-2016-07-04-NMB",
    ("2016-07-25", "HIDCL", "volume"): "P266-OHV-2016-07-25-HIDCL",
}
APPLICABLE = {("CANDIDATE_CHANGE_TO_CONTROL", "NUMERICALLY_VERIFIED")}
HELD_KEY = ("2016-07-04", "NMB", "low")
DEPENDENT_FIELDS = {"volume": ["turnover", "txn_count"]}


class StagingError(ValueError):
    """A fail-closed staging validation error."""


def _require(condition, message):
    if not condition:
        raise StagingError(message)


def _decimal(value):
    try:
        if value in (None, ""):
            return None
        result = Decimal(str(value).strip().replace(",", ""))
        return result if result.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def _rel(path: Path) -> str:
    return str(path.resolve().relative_to(ROOT.resolve()))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git_blob_sha1_bytes(data: bytes) -> str:
    header = b"blob " + str(len(data)).encode("ascii") + b"\0"
    return hashlib.sha1(header + data).hexdigest()


def git_blob_sha1(path: Path) -> str:
    return git_blob_sha1_bytes(path.read_bytes())


def _parse_disposition(data: bytes):
    with io.StringIO(data.decode("utf-8"), newline="") as stream:
        reader = csv.DictReader(stream)
        required = {
            "gap_id", "trade_date", "symbol", "field", "recon", "control",
            "srijan", "socrateai", "candidate_value", "disposition",
            "status", "admitted_records", "review_note",
        }
        _require(reader.fieldnames is not None and required.issubset(reader.fieldnames),
                 "disposition schema missing required columns")
        return list(reader)


def load_dispositions(path: Path):
    return _parse_disposition(path.read_bytes())


def applicable_rows(rows):
    return [row for row in rows
            if (row["disposition"], row["status"]) in APPLICABLE
            and row["candidate_value"].strip() != ""]


def _csv_rows(path: Path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def _csv_rows_bytes(data: bytes):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8"), newline="")))


def _parse_detail(value):
    result = {}
    for part in (value or "").split("|"):
        if "=" in part:
            key, raw = part.split("=", 1)
            result[key.strip()] = _decimal(raw)
    return result


def validate_disposition_evidence(rows, p306_rows, p307_audit_rows,
                                  p307_ledger_rows, results):
    """Bind all six exact keys to P306/P307/P309 evidence; no label-only trust."""
    keys = [(r["trade_date"], r["symbol"], r["field"]) for r in rows]
    _require(len(keys) == len(set(keys)), "duplicate disposition key")
    _require({k: EXPECTED_KEYS[k] for k in keys if k in EXPECTED_KEYS}
             == EXPECTED_KEYS, "disposition does not cover the exact six-key set")
    _require(len(rows) == 16, "unexpected disposition row count")
    # P306 rows are per-field: the same gap_id legitimately repeats across
    # fields (e.g. NLG low + volume), so key by (gap_id, field).
    p306 = {(r["gap_id"], r["field"]): r for r in p306_rows}
    p307a = {r["gap_id"]: r for r in p307_audit_rows}
    p307l = {r["gap_id"]: r for r in p307_ledger_rows}
    _require(len(p306) == len(p306_rows), "duplicate P306 gap_id+field keys")
    _require(len(p307a) == len(p307_audit_rows), "duplicate P307 audit gap IDs")
    _require(len(p307l) == len(p307_ledger_rows), "duplicate P307 ledger gap IDs")

    for row in rows:
        key = (row["trade_date"], row["symbol"], row["field"])
        if key not in EXPECTED_KEYS:
            continue
        gap_id = EXPECTED_KEYS[key]
        _require(row["gap_id"] == gap_id, f"gap ID mismatch for {key}")
        a, b, ledger = (p306.get((gap_id, row["field"])),
                        p307a.get(gap_id), p307l.get(gap_id))
        _require(a is not None and b is not None and ledger is not None,
                 f"missing P306/P307 evidence for {gap_id}")
        _require((a["trade_date"], a["symbol"], a["field"]) == key,
                 f"P306 key mismatch for {gap_id}")
        _require(_decimal(a["original_recon_value"]) == _decimal(row["recon"]),
                 f"P306 recon mismatch for {gap_id}")
        detail = _parse_detail(a["detail"])
        for source in ("recon", "control", "srijan"):
            _require(detail.get(source) == _decimal(row[source]),
                     f"P306 {source} value mismatch for {gap_id}")
        _require(_decimal(a["proposed_consensus_value"]) == _decimal(row["candidate_value"]),
                 f"P306 candidate mismatch for {gap_id}")
        _require(b["audit_passed"] == "True", f"P307 audit not passed for {gap_id}")
        field_detail = json.loads(b["field_detail"])
        match = next((x for x in field_detail if x.get("field") == row["field"]), None)
        _require(match is not None, f"P307 field detail missing for {gap_id}")
        for source in ("recon", "control", "srijan"):
            _require(_decimal(match.get(source)) == _decimal(row[source]),
                     f"P307 {source} value mismatch for {gap_id}")
        _require(ledger["audit_result"] == "PASS",
                 f"P307 reconciliation not PASS for {gap_id}")
        _require(ledger["admitted_records"] == "0",
                 f"nonzero admission in P307 ledger for {gap_id}")

    # The P309 raw-tape report is the exact numerical authority for these keys.
    volume = {(x["date"], x["symbol"]): x
              for x in results.get("volume_reconciliation", [])}
    for row in rows:
        key = (row["trade_date"], row["symbol"], row["field"])
        if key not in EXPECTED_KEYS:
            continue
        if row["field"] == "volume":
            evidence = volume.get((row["trade_date"], row["symbol"]))
            _require(evidence is not None
                     and evidence["status"] == "DUPLICATE_DELTA_RECONCILED",
                     f"duplicate-volume evidence missing for {row['gap_id']}")
            _require(_decimal(evidence["raw_volume"]) == _decimal(row["recon"])
                     and _decimal(evidence["unique_volume"]) == _decimal(row["candidate_value"]),
                     f"duplicate-volume values mismatch for {row['gap_id']}")
            _require(bool(evidence.get("repeated_rows")),
                     f"duplicate contract proof missing for {row['gap_id']}")
        else:
            evidence = results["nmb_low_price_analysis"][row["trade_date"]]
            _require(_decimal(evidence["min_rate"]) == _decimal(row["recon"]),
                     f"NMB raw low mismatch for {row['gap_id']}")
            _require(_decimal(evidence["official_api_low_excluding_print"])
                     == _decimal(row["candidate_value"]),
                     f"NMB official low mismatch for {row['gap_id']}")
            if row["trade_date"] == "2015-11-29":
                _require(evidence["turnover_match"] is True,
                         "2015-11-29 NMB exact turnover match missing")
                _require(row["disposition"] == "CANDIDATE_CHANGE_TO_CONTROL"
                         and row["status"] == "NUMERICALLY_VERIFIED",
                         "2015-11-29 NMB derived-bar candidate disposition mismatch")
            else:
                _require(evidence["turnover_match"] is False,
                         "2016-07-04 NMB turnover delta was lost")
                _require(row["disposition"] == "CANDIDATE_RETAIN_RECON"
                         and row["status"] == "PENDING_NUMERICAL_ACCEPTANCE",
                         "2016-07-04 NMB must remain held")
    eligible = applicable_rows(rows)
    _require(len(eligible) == 5, "expected exactly five eligible research candidates")
    _require({(r["trade_date"], r["symbol"], r["field"]) for r in eligible}
             == {k for k in EXPECTED_KEYS if k != HELD_KEY},
             "eligible set is not exactly the five named P309 keys")
    _require(not any((r["trade_date"], r["symbol"], r["field"]) == HELD_KEY
                     for r in eligible), "held NMB 2016-07-04 key became eligible")
    return eligible


def _safe_out_dir(out_dir: Path, _internal: bool = False) -> Path:
    staging_root = ROOT / "data" / "staging"
    _require(not staging_root.is_symlink(), "staging root must not be a symlink")
    root = staging_root.resolve()
    # Inspect the lexical path before resolve(), which would hide symlinks.
    candidate = Path(os.path.abspath(out_dir.expanduser()))
    try:
        rel = candidate.relative_to(staging_root)
    except ValueError:
        raise StagingError("output must be a child of data/staging")
    # Direct children only: a nested destination could live inside another
    # published bundle, whose exact-file-set verification would then reject
    # both itself and the nested publication.
    _require(len(rel.parts) == 1, "output must be a direct child of data/staging")
    if not _internal:
        # Dot-prefixed names are reserved for in-flight working directories
        # and rollback captures; they must never be selectable destinations.
        _require(not candidate.name.startswith("."),
                 "output name must not use the reserved dot prefix")
    current = staging_root
    for part in rel.parts:
        current = current / part
        _require(not current.is_symlink(), "symlink in output path is forbidden")
    # The resolved destination must also stay inside the resolved staging
    # root (guards `..` and symlinked ancestors such as /var -> /private/var).
    resolved_candidate = candidate.resolve(strict=False)
    _require(resolved_candidate != root and root in resolved_candidate.parents,
             "output must resolve inside data/staging")
    recon = RECON_DIR.resolve()
    _require(resolved_candidate != recon and recon not in resolved_candidate.parents
             and resolved_candidate not in recon.parents,
             "output may not alias or contain reconstructed source data")
    return candidate


def _read_pinned_bytes(path: Path, pin: str, label: str) -> bytes:
    """Read a pinned input once; the pin binds these exact bytes."""
    _require(path.is_file() and not path.is_symlink(), f"pinned evidence missing: {label}")
    data = path.read_bytes()
    _require(git_blob_sha1_bytes(data) == pin, f"pinned evidence blob mismatch: {label}")
    return data


def verify_pinned_inputs(rows):
    """Verify trusted file pins, raw tape SHA-256s, and exact disposition coverage."""
    paths = {
        "disposition": DISPOSITION, "results": RESULTS, "p306": P306_CSV,
        "p307_audit": P307_AUDIT, "p307_ledger": P307_LEDGER,
        "p272": P272_CSV, "p301": P301_CSV,
    }
    pinned = {key: _read_pinned_bytes(path, EVIDENCE_BLOB_PINS[key], key)
              for key, path in paths.items()}
    p213 = {}
    for date, expected_blob in P213_BLOB_PINS.items():
        source = RECON_DIR / f"{date}.csv"
        _require(source.is_file() and not source.is_symlink(),
                 f"P213 source missing: {date}")
        data = source.read_bytes()
        _require(git_blob_sha1_bytes(data) == expected_blob,
                 f"P213 source blob mismatch: {date}")
        p213[date] = {"bytes": data, "rows": _csv_rows_bytes(data)}

    # Parse the disposition from the same pinned bytes that passed the blob
    # check; never re-read the pathname for this comparison.
    pinned_rows = _parse_disposition(pinned["disposition"])
    _require(rows == pinned_rows, "caller disposition rows differ from pinned disposition file")
    results = json.loads(pinned["results"].decode("utf-8"))
    _require(results.get("admitted_records") == 0
             and results.get("production_activation") is False,
             "P309 evidence package has unsafe admission state")
    evidence_rows = validate_disposition_evidence(
        rows, _csv_rows_bytes(pinned["p306"]), _csv_rows_bytes(pinned["p307_audit"]),
        _csv_rows_bytes(pinned["p307_ledger"]), results)

    raw_tapes = dict(results.get("tool_input_sha256", {}))
    for analysis in results.get("nmb_low_price_analysis", {}).values():
        raw_tapes[analysis["floorsheet"]] = analysis["floorsheet_sha256"]
    _require(len(raw_tapes) == 5, "expected exactly five pinned raw floorsheet inputs")
    for name, expected_sha in raw_tapes.items():
        source = Path(name)
        _require(source.is_file() and not source.is_symlink(),
                 f"pinned raw floorsheet tape unavailable: {name}")
        _require(sha256_file(source) == expected_sha,
                 f"raw floorsheet SHA-256 mismatch: {name}")

    for row in rows:
        key = (row["trade_date"], row["symbol"], row["field"])
        if key not in EXPECTED_KEYS:
            continue
        source_rows = [r for r in p213[row["trade_date"]]["rows"]
                       if r.get("date") == row["trade_date"]
                       and r.get("symbol") == row["symbol"]]
        _require(len(source_rows) == 1,
                 f"P213 exact date/symbol coverage mismatch: {row['gap_id']}")
        _require(_decimal(source_rows[0].get(row["field"])) == _decimal(row["recon"]),
                 f"P213 original value mismatch: {row['gap_id']}")
    return {
        "eligible_rows": evidence_rows,
        "rows": rows,
        "p213": p213,
        "raw_tape_sha256": raw_tapes,
        "input_blob_sha1": {
            **EVIDENCE_BLOB_PINS,
            **{f"p213/{d}": sha for d, sha in P213_BLOB_PINS.items()},
        },
    }


def _render_outputs(rows, inputs):
    by_date = {}
    for row in inputs["eligible_rows"]:
        by_date.setdefault(row["trade_date"], []).append(row)
    # A held key still ships its unchanged daily bar so readers receive the
    # promised 587.0 value instead of an unexplained gap in the bundle.
    if any((r["trade_date"], r["symbol"], r["field"]) == HELD_KEY for r in rows):
        by_date.setdefault(HELD_KEY[0], [])
    outputs = {}
    file_records = []
    for date, corrections in sorted(by_date.items()):
        src = RECON_DIR / f"{date}.csv"
        entry = inputs["p213"][date]
        raw = entry["bytes"]
        if not corrections:
            outputs[f"{date}.csv"] = raw
            file_records.append({
                "date": date,
                "source": _rel(src),
                "source_sha256": hashlib.sha256(raw).hexdigest(),
                "source_git_blob_sha1": git_blob_sha1_bytes(raw),
                "output": f"{date}.csv",
                "output_sha256": hashlib.sha256(raw).hexdigest(),
                "changed_rows": [],
                "held_only": True,
            })
            continue
        text = raw.decode("utf-8")
        eol = "\r\n" if "\r\n" in text[:4096] else "\n"
        reader = csv.DictReader(io.StringIO(text, newline=""))
        fieldnames = reader.fieldnames
        _require(fieldnames is not None and "date" in fieldnames
                 and "symbol" in fieldnames, f"invalid P213 CSV schema: {date}")
        source_rows = list(reader)
        wanted = {(r["symbol"], r["field"]): r for r in corrections}
        _require(len(wanted) == len(corrections), f"duplicate target key in {date}")
        found = Counter()
        changed = []
        for row in source_rows:
            _require(row["date"] == date, f"wrong-date row in P213 source: {date}")
            for (symbol, field), correction in wanted.items():
                if row["symbol"] != symbol:
                    continue
                found[(symbol, field)] += 1
                old, new = row[field], correction["candidate_value"].strip()
                expected_old = correction["recon"].strip()
                if old == new:
                    state = "already_applied"
                else:
                    _require(old == expected_old,
                             f"unexpected original value for {date}/{symbol}/{field}")
                    row[field] = new
                    state = "applied"
                changed.append({
                    "gap_id": correction["gap_id"], "symbol": symbol,
                    "field": field, "old": old, "new": new, "state": state,
                    "basis": ("OFFICIAL_DAILY_BAR_LOW_EXCLUDES_VALID_FLOORSHEET_PRINT"
                              if correction["trade_date"] == "2015-11-29"
                              and correction["symbol"] == "NMB" else "DUPLICATE_CONTRACT_DELTA"),
                    "raw_floorsheet_modified": False,
                    "dependent_fields_unchanged": sorted(DEPENDENT_FIELDS.get(field, [])),
                })
        for correction in corrections:
            _require(found[(correction["symbol"], correction["field"])] == 1,
                     f"exact target coverage not one row: {correction['gap_id']}")
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=fieldnames, lineterminator=eol)
        writer.writeheader()
        writer.writerows(source_rows)
        output_bytes = output.getvalue().encode("utf-8")
        outputs[f"{date}.csv"] = output_bytes
        file_records.append({
            "date": date,
            "source": _rel(src),
            "source_sha256": hashlib.sha256(raw).hexdigest(),
            "source_git_blob_sha1": git_blob_sha1_bytes(raw),
            "output": f"{date}.csv",
            "output_sha256": hashlib.sha256(output_bytes).hexdigest(),
            "changed_rows": changed,
        })
    held = [{
        "gap_id": EXPECTED_KEYS[HELD_KEY],
        "date": HELD_KEY[0], "symbol": HELD_KEY[1], "field": HELD_KEY[2],
        "reason": "turnover_delta_npr_1_exact_match_false",
        "staged": False,
    }]
    manifest = {
        "schema_version": 2,
        "stamp": STAMP,
        "admitted_records": 0,
        "production_activation": False,
        "scope": "research-only derived copies; all source files read-only",
        "input_blob_sha1": inputs["input_blob_sha1"],
        "raw_tape_sha256": inputs["raw_tape_sha256"],
        "files": file_records,
        "held": held,
        "skipped": [],
    }
    return manifest, outputs


def _rename_noreplace(src: Path, dst: Path) -> None:
    """Atomically rename src to dst, failing if dst exists in any form.

    POSIX rename(2) silently replaces an existing *empty* directory, which
    would let a publisher take a name reserved by another process. Use the
    platform no-replace primitives where available; elsewhere fall back to
    rename(2) (the post-publish verification still applies).
    """
    src_b = os.fsencode(str(src))
    dst_b = os.fsencode(str(dst))
    if sys.platform == "darwin":
        libc_name = ctypes.util.find_library("c") or "libc.dylib"
        libc = ctypes.CDLL(libc_name, use_errno=True)
        renamex_np = libc.renamex_np
        renamex_np.restype = ctypes.c_int
        renamex_np.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        RENAME_EXCL = 0x00000004
        if renamex_np(src_b, dst_b, RENAME_EXCL) != 0:
            err = ctypes.get_errno()
            raise OSError(err, os.strerror(err), str(src), str(dst))
        return
    if sys.platform.startswith("linux"):
        libc = ctypes.CDLL(None, use_errno=True)
        renameat2 = libc.renameat2
        renameat2.restype = ctypes.c_int
        renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p,
                              ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        AT_FDCWD = -100
        RENAME_NOREPLACE = 0x00000001
        if renameat2(AT_FDCWD, src_b, AT_FDCWD, dst_b, RENAME_NOREPLACE) != 0:
            err = ctypes.get_errno()
            raise OSError(err, os.strerror(err), str(src), str(dst))
        return
    os.rename(src, dst)


def apply_corrections(out_dir: Path, rows):
    """Publish a complete verified staging directory atomically; never overwrite."""
    target = _safe_out_dir(out_dir)
    inputs = verify_pinned_inputs(rows)
    manifest, outputs = _render_outputs(rows, inputs)
    if target.exists():
        existing = verify(target)
        _require(existing["ok"], "existing staging directory is not a valid idempotent replay")
        return json.loads((target / MANIFEST_NAME).read_text(encoding="utf-8"))

    target.parent.mkdir(parents=True, exist_ok=True)
    parent_ino = target.parent.stat().st_ino
    # Build the complete bundle (manifest last) in a private sibling, then
    # publish with a single atomic rename. An interrupted apply leaves only
    # the dot-prefixed temp residue, which never occupies the final name and
    # is safe for a retry; no partial output is ever visible at target.
    temp_dir = Path(tempfile.mkdtemp(prefix=".p309-exact-key-", dir=target.parent))
    try:
        for name, data in outputs.items():
            file_path = temp_dir / name
            with file_path.open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
        manifest_path = temp_dir / MANIFEST_NAME
        with manifest_path.open("x", encoding="utf-8", newline="") as stream:
            stream.write(json.dumps(manifest, sort_keys=True, indent=1) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        try:
            fd = os.open(temp_dir, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        except OSError:
            pass
        try:
            _rename_noreplace(temp_dir, target)
        except OSError:
            # A concurrent publisher reserved the name first, or the target
            # appeared between the existence check and the rename. Adopt the
            # winner's output only when it verifies completely.
            existing = verify(target)
            _require(existing["ok"],
                     "concurrent staging publication failed verification")
            return json.loads(
                (target / MANIFEST_NAME).read_text(encoding="utf-8"))
        # The manifest is inside the renamed tree, so the publish is already
        # atomic; fsync the parent so the new name survives a crash.
        try:
            fd = os.open(target.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        except OSError:
            pass
        # Re-check that the published tree still sits under the same staging
        # parent that passed _safe_out_dir; a swapped ancestor fails closed.
        _require(target.parent.stat().st_ino == parent_ino,
                 "staging parent changed during publication")
        published = _safe_out_dir(target)
        _require(published == target or published.resolve() == target.resolve(),
                 "published path failed containment re-check")
    finally:
        if temp_dir.exists() and not temp_dir.is_symlink():
            shutil.rmtree(temp_dir)
    return manifest


def verify(out_dir: Path, _internal: bool = False):
    """Recompute expected output from trusted inputs; manifest alone is not authority."""
    try:
        target = _safe_out_dir(out_dir, _internal=_internal)
        mpath = target / MANIFEST_NAME
        _require(mpath.is_file() and not mpath.is_symlink(), "manifest_missing")
        rows = load_dispositions(DISPOSITION)
        inputs = verify_pinned_inputs(rows)
        expected_manifest, expected_outputs = _render_outputs(rows, inputs)
        manifest_bytes = mpath.read_bytes()
        manifest = json.loads(manifest_bytes.decode("utf-8"))
        _require(manifest == expected_manifest, "manifest_does_not_match_recomputed_evidence")
        expected_names = set(expected_outputs) | {MANIFEST_NAME}
        actual_names = {p.name for p in target.iterdir()}
        _require(actual_names == expected_names, "staging_directory_contains_unexpected_files")
        problems = []
        for name, expected in expected_outputs.items():
            path = target / name
            if path.is_symlink() or not path.is_file():
                problems.append({"file": name, "problem": "missing_or_unsafe"})
            elif path.read_bytes() != expected:
                problems.append({"file": name, "problem": "recomputed_output_mismatch"})
        return {
            "ok": not problems, "problems": problems,
            "files_checked": len(expected_outputs),
            "changed_rows": sum(len(f["changed_rows"]) for f in expected_manifest["files"]),
            "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        }
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        return {"ok": False, "reason": str(exc), "problems": []}


def rollback(out_dir: Path):
    """Remove only the verified publication instance; never touch a replacement."""
    try:
        target = _safe_out_dir(out_dir)
        # Bind to the directory instance before verification so a replacement
        # published mid-check can never be mistaken for the verified bundle.
        instance_ino = target.stat().st_ino
        audit = verify(target)
        _require(audit["ok"], "refusing rollback: staging verification failed")
        _require(target.stat().st_ino == instance_ino,
                 "refusing rollback: publication instance changed during verification")
        manifest_bytes = (target / MANIFEST_NAME).read_bytes()
        _require(hashlib.sha256(manifest_bytes).hexdigest()
                 == audit["manifest_sha256"],
                 "refusing rollback: publication instance changed after verification")
        manifest = json.loads(manifest_bytes.decode("utf-8"))
        for item in manifest["files"]:
            path = target / item["output"]
            _require(path.parent == target and not path.is_symlink() and path.is_file(),
                     "refusing rollback: unsafe output path")
        # Atomically capture the verified instance under a private name before
        # deleting anything. Deletion is then bound to exactly the bundle that
        # passed verification: a concurrently republished directory at the
        # original path is a different inode and is never touched.
        trash = target.with_name(
            f".{target.name}.rollback-{os.getpid()}-{os.urandom(8).hex()}")
        # Re-check identity immediately before the capture so the window
        # between verification and rename stays minimal.
        _require(target.stat().st_ino == instance_ino,
                 "refusing rollback: publication instance changed before capture")
        os.rename(target, trash)
        if trash.stat().st_ino != instance_ino:
            # A different directory was captured; restore it untouched. If the
            # public name was reserved meanwhile, never overwrite the
            # reservation: preserve the captured bundle and report its path.
            try:
                _rename_noreplace(trash, target)
            except OSError:
                raise StagingError(
                    "refusing rollback: publication instance changed; "
                    f"captured bundle preserved at {trash}")
            raise StagingError("refusing rollback: publication instance changed")
        # The inode binding does not cover in-place edits: re-verify the
        # captured bundle at its private path before deleting any bytes.
        captured = verify(trash, _internal=True)
        if not captured["ok"]:
            try:
                _rename_noreplace(trash, target)
            except OSError:
                raise StagingError(
                    "refusing rollback: captured bundle failed re-verification; "
                    f"preserved at {trash}")
            raise StagingError(
                "refusing rollback: captured bundle failed re-verification")
        try:
            for item in manifest["files"]:
                (trash / item["output"]).unlink()
            (trash / MANIFEST_NAME).unlink()
            trash.rmdir()
        except OSError as exc:
            # Residue remains under the private .rollback name only; it cannot
            # block a fresh publication at the original path, and the path is
            # reported so operators can identify it for recovery.
            raise StagingError(
                f"rollback interrupted; residue preserved at {trash}: {exc}")
        return {"ok": True, "removed": str(target),
                "sources_verified_unmodified": len(manifest["files"])}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"ok": False, "reason": str(exc)}


def recover(out_dir: Path):
    """Finish cleanup of tool-owned residue; never deletes unverified content.

    Two residue classes exist after an interrupted operation:
    - ``.p309-exact-key-*`` apply working dirs: never published, always safe
      to remove.
    - ``.*.rollback-*`` rollback captures: a complete verified bundle may be
      removed; an incomplete or tampered capture is preserved and reported
      for operator review rather than treated as a published bundle.
    """
    try:
        name = Path(os.path.abspath(out_dir.expanduser())).name
        is_temp = ".p309-exact-key-" in name
        is_capture = ".rollback-" in name
        _require(is_temp or is_capture,
                 "recovery target must be a .p309-exact-key-* or .rollback-* residue")
        target = _safe_out_dir(out_dir, _internal=True)
        _require(target.is_dir() and not target.is_symlink(),
                 "recovery target is not a directory")
        if is_temp:
            shutil.rmtree(target)
            return {"ok": True, "removed": str(target), "mode": "apply_temp"}
        audit = verify(target, _internal=True)
        if not audit["ok"]:
            return {"ok": False, "mode": "rollback_capture",
                    "reason": "capture failed verification; preserved for "
                              "operator review",
                    "path": str(target)}
        manifest = json.loads(
            (target / MANIFEST_NAME).read_text(encoding="utf-8"))
        for item in manifest["files"]:
            path = target / item["output"]
            _require(path.parent == target and not path.is_symlink()
                     and path.is_file(), "refusing recovery: unsafe output path")
        for item in manifest["files"]:
            (target / item["output"]).unlink()
        (target / MANIFEST_NAME).unlink()
        target.rmdir()
        return {"ok": True, "removed": str(target), "mode": "verified_capture"}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"ok": False, "reason": str(exc)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disposition", type=Path, default=DISPOSITION)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--rollback", action="store_true")
    parser.add_argument("--recover", action="store_true",
                        help="clean up .p309-exact-key-* or .rollback-* residue")
    args = parser.parse_args()
    try:
        _require(args.disposition.resolve() == DISPOSITION.resolve(),
                 "custom disposition paths are forbidden; use the pinned register")
        if args.recover:
            result = recover(args.out)
            print(json.dumps(result, indent=1))
            return 0 if result["ok"] else 1
        if args.rollback:
            result = rollback(args.out)
            print(json.dumps(result, indent=1))
            return 0 if result["ok"] else 1
        if args.verify:
            result = verify(args.out)
            print(json.dumps(result, indent=1))
            return 0 if result["ok"] else 1
        rows = load_dispositions(DISPOSITION)
        manifest = apply_corrections(args.out, rows)
        print(json.dumps({
            "ok": True, "files_written": len(manifest["files"]),
            "changed_rows": sum(len(f["changed_rows"]) for f in manifest["files"]),
            "held": manifest["held"], "out": str(args.out),
            "admitted_records": 0,
        }, indent=1))
        return 0
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=1))
        return 1


if __name__ == "__main__":
    sys.exit(main())
