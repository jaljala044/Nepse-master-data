"""Incremental import of verified candidate packages with rollback.

Consumes ``nepse-turnover-input/v1`` manifests produced by
``issue109_mapping.resolve`` (or any manifest accepted by
``turnover_candidates.load_manifest``).  Every source file is re-hashed before
parsing; records are appended to an append-only JSONL store with a journal so
each import batch can be rolled back exactly.

Duplicate protection: the store key is ``(symbol, security_id, trade_date,
source_id)``.  Re-importing an identical payload is counted as
``already_present``; re-importing a *different* payload for a stored key is a
conflict and aborts the whole batch before any write.  Nothing here touches
the canonical ledger or admission state: ``admitted_records`` stays 0.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import tempfile
from pathlib import Path

try:
    from . import turnover_candidates as tc
except ImportError:  # direct script execution
    import turnover_candidates as tc

STORE_SCHEMA = "issue109-candidate-store/v1"
OBSERVATIONS = "observations.jsonl"
JOURNAL = "journal.jsonl"
INDEX = "index.json"
STATE = "state.json"


class StoreError(ValueError):
    pass


class DuplicateConflict(StoreError):
    pass


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _store_paths(store: Path) -> dict[str, Path]:
    return {name: store / name for name in (OBSERVATIONS, JOURNAL, INDEX, STATE)}


def init_store(store: Path) -> None:
    store.mkdir(parents=True, exist_ok=True)
    paths = _store_paths(store)
    for name in (OBSERVATIONS, JOURNAL):
        paths[name].touch(exist_ok=True)
    if not paths[INDEX].exists():
        paths[INDEX].write_text("{}\n", encoding="utf-8")
    if not paths[STATE].exists():
        paths[STATE].write_text(json.dumps({
            "schema": STORE_SCHEMA, "admitted_records": 0, "production": "HOLD",
            "ai_buy": "DISABLED", "next_batch": 1, "records": 0,
        }, sort_keys=True) + "\n", encoding="utf-8")


def _read_index(store: Path) -> dict[str, str]:
    raw = (_store_paths(store)[INDEX]).read_text(encoding="utf-8").strip()
    return json.loads(raw) if raw else {}


def _write_json_atomic(path: Path, payload) -> None:
    data = (json.dumps(payload, sort_keys=True) + "\n").encode("utf-8")
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _append_line(path: Path, line: str) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _iter_observations(store: Path):
    path = _store_paths(store)[OBSERVATIONS]
    if not path.exists():
        return
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                yield json.loads(line)


def _rebuild_index(store: Path) -> dict[str, str]:
    index = {}
    for record in _iter_observations(store):
        if record.get("rolled_back"):
            continue
        index[record["dedupe_key"]] = record["payload_sha256"]
    return index


def _load_consistent_index(store: Path) -> dict[str, str]:
    """Return the dedupe index, rebuilding it if the log and index diverged
    (e.g. after an interrupted import)."""
    index = _read_index(store)
    lines = sum(1 for _ in _iter_observations(store))
    if lines != len(index):
        index = _rebuild_index(store)
        _write_json_atomic(_store_paths(store)[INDEX], index)
    return index


def status(store: Path) -> dict:
    init_store(store)
    state = json.loads(_store_paths(store)[STATE].read_text(encoding="utf-8"))
    index = _read_index(store)
    return {**state, "indexed_records": len(index),
            "journal_batches": sum(1 for _ in _iter_journal(store))}


def _iter_journal(store: Path):
    path = _store_paths(store)[JOURNAL]
    if not path.exists():
        return
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                yield json.loads(line)


def _load_package(manifest_path: Path, manifest_sha256: str):
    """Verify the package manifest bytes, then every declared source file."""
    raw = manifest_path.read_bytes()
    if _sha256_bytes(raw) != manifest_sha256.lower():
        raise StoreError("candidate manifest SHA-256 mismatch")
    # load_manifest re-reads and re-hashes the manifest, then validates the
    # schema, source metadata, paths and per-file SHA-256 declarations.
    return tc.load_manifest(manifest_path, manifest_sha256)


def import_package(store: Path, manifest_path: Path, manifest_sha256: str) -> dict:
    """Import one verified package. Returns per-batch counts."""
    init_store(store)
    sources = _load_package(manifest_path, manifest_sha256)
    index = _load_consistent_index(store)
    state = json.loads(_store_paths(store)[STATE].read_text(encoding="utf-8"))

    staged = []
    already = 0
    for source, path in sources:
        raw = tc.snapshot(path, source["sha256"])
        columns = source["columns"]
        seen = set()
        for ordinal, raw_row in enumerate(
                tc.csv_rows(raw, set(columns.values())), 2):
            row = {field: raw_row[column] for field, column in columns.items()}
            identity = (row["symbol"].strip(), row["security_id"].strip(),
                        row["trade_date"].strip())
            if identity in seen:
                raise StoreError(f"duplicate key inside source {source['id']}: {identity!r}")
            seen.add(identity)
            payload = {k: row[k] for k in sorted(columns)}
            payload_hash = _sha256_bytes(
                json.dumps(payload, sort_keys=True).encode("utf-8"))
            dedupe_key = "|".join((*identity, source["id"]))
            existing = index.get(dedupe_key)
            if existing == payload_hash:
                already += 1
                continue
            if existing is not None:
                raise DuplicateConflict(
                    f"conflicting payload for {dedupe_key}: stored {existing}, "
                    f"incoming {payload_hash}")
            staged.append({
                "symbol": identity[0], "security_id": identity[1],
                "trade_date": identity[2], "source_id": source["id"],
                "source_sha256": source["sha256"], "source_row": ordinal,
                "dedupe_key": dedupe_key, "payload_sha256": payload_hash,
                "payload": payload,
                "cohort": source["cohort"], "kind": source["kind"],
                "certified": False, "admitted": False,
            })
        if len(seen) != source["rows"]:
            raise StoreError(f"row count mismatch for source {source['id']}")

    result = {"batch_id": None, "imported": 0, "already_present": already,
              "sources": len(sources), "admitted_records": 0}
    if not staged:
        return result

    batch_id = f"batch-{state['next_batch']:06d}"
    for record in staged:
        record["batch_id"] = batch_id
    paths = _store_paths(store)
    with paths[OBSERVATIONS].open("a", encoding="utf-8") as handle:
        for record in staged:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    for record in staged:
        index[record["dedupe_key"]] = record["payload_sha256"]
    _write_json_atomic(paths[INDEX], index)
    state["next_batch"] += 1
    state["records"] = state.get("records", 0) + len(staged)
    _write_json_atomic(paths[STATE], state)
    _append_line(paths[JOURNAL], json.dumps({
        "event": "import", "batch_id": batch_id,
        "manifest_sha256": manifest_sha256,
        "records": len(staged), "already_present": already,
        "admitted_records": 0,
    }, sort_keys=True))
    result.update(batch_id=batch_id, imported=len(staged))
    return result


def rollback(store: Path, batch_id: str) -> dict:
    """Remove every record written by ``batch_id`` and rebuild the index."""
    init_store(store)
    paths = _store_paths(store)
    kept = []
    removed = 0
    for record in _iter_observations(store):
        if record.get("batch_id") == batch_id and not record.get("rolled_back"):
            removed += 1
            continue
        kept.append(record)
    if removed == 0:
        raise StoreError(f"no active records for batch {batch_id}")
    tmp = paths[OBSERVATIONS].with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        for record in kept:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, paths[OBSERVATIONS])
    index = _rebuild_index(store)
    _write_json_atomic(paths[INDEX], index)
    state = json.loads(paths[STATE].read_text(encoding="utf-8"))
    state["records"] = len(index)
    _write_json_atomic(paths[STATE], state)
    _append_line(paths[JOURNAL], json.dumps({
        "event": "rollback", "batch_id": batch_id, "removed": removed,
        "admitted_records": 0,
    }, sort_keys=True))
    return {"batch_id": batch_id, "removed": removed, "remaining": len(index),
            "admitted_records": 0}
