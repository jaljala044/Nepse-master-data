#!/usr/bin/env python3
"""Atomic, truncation-safe progress-register updater.

Fixes the confirmed register-truncation failure mode (a read-after-
truncate bug destroyed 2,884 register lines on 2026-12-01). All
updates go through this tool:

  prepend  insert a new entry at the top, atomically
  verify   check the register still contains every entry header it
           had at a recorded baseline (or just structural sanity)

Safety properties:
  - previous content is read FULLY before any write;
  - the new content must contain the previous content verbatim as a
    suffix (prepend semantics) — any loss is rejected BEFORE write;
  - every `## ` entry header present before must still be present;
  - write is tmp-file + fsync + os.replace (atomic on POSIX);
  - an flock()ed sidecar serializes concurrent updaters;
  - `--expect-sha256` optionally pins the previous file hash so a
    stale/concurrent edit is rejected rather than silently merged.

Usage:
  python3 tools/progress_register_update.py prepend REGISTER ENTRY.md \
      [--expect-sha256 HEX] [--lock-timeout 10]
  python3 tools/progress_register_update.py verify REGISTER
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

HEADER_RE = re.compile(r"^##[^\n]*", re.M)


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _headers(text: str) -> list[str]:
    return [m.group(0).strip() for m in HEADER_RE.finditer(text)]


def _git_head(repo_dir: Path):
    """Current HEAD of the git worktree containing repo_dir.
    Returns None when not inside a git worktree."""
    import subprocess
    try:
        out = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=15)
        return out.stdout.strip() if out.returncode == 0 else None
    except Exception:
        return None


def prepend(register: Path, entry_text: str,
            expect_sha256: str | None = None,
            expect_head: str | None = None,
            lock_timeout: float = 10.0) -> dict:
    register = Path(register)
    lock_path = register.with_suffix(register.suffix + ".lock")
    deadline = time.time() + lock_timeout
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        while True:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.time() > deadline:
                    raise TimeoutError(
                        f"register lock timeout: {lock_path}")
                time.sleep(0.05)
        # cross-workspace concurrency guard: the caller can pin the git
        # HEAD it based its entry on; a moved HEAD means another agent
        # committed register changes this update wasn't built against.
        if expect_head:
            head = _git_head(register.parent)
            if head is None:
                raise ValueError(
                    "--expect-head supplied but register is not inside "
                    "a git worktree — cannot verify")
            if head != expect_head:
                raise ValueError(
                    f"git HEAD mismatch: expected {expect_head}, found "
                    f"{head} — concurrent register update detected; "
                    "rebase your entry and retry")
        existed = register.exists()
        old = register.read_bytes() if existed else b""
        old_sha = sha256_bytes(old) if existed else None
        if expect_sha256 and old_sha != expect_sha256:
            raise ValueError(
                f"register sha256 mismatch: expected {expect_sha256}, "
                f"found {old_sha} — refusing to merge over concurrent "
                "or unexpected content")
        old_text = old.decode("utf-8")
        entry = entry_text.strip() + "\n\n"
        if not entry_text.strip():
            raise ValueError("empty entry refused")
        # idempotent: entry header already present -> no-op
        new_headers = _headers(entry_text)
        old_header_set = set(_headers(old_text))
        if new_headers and all(h in old_header_set for h in new_headers):
            return {"status": "already_present", "sha256_before": old_sha,
                    "sha256_after": old_sha, "bytes": len(old)}
        new_text = entry + old_text
        new_bytes = new_text.encode("utf-8")
        # TRUNCATION GUARD: previous content must survive verbatim.
        if existed:
            if not new_text.endswith(old_text):
                raise ValueError(
                    "truncation guard: previous content is not a "
                    "verbatim suffix of the new content — refusing")
            lost = [h for h in _headers(old_text)
                    if h not in _headers(new_text)]
            if lost:
                raise ValueError(
                    f"truncation guard: {len(lost)} entry headers would "
                    f"be lost: {lost[:3]}")
            if len(new_bytes) <= len(old):
                raise ValueError(
                    "truncation guard: new content is not larger than "
                    "previous content — refusing")
        # atomic write: tmp in same dir + fsync + replace
        fd, tmp = tempfile.mkstemp(dir=str(register.parent),
                                   prefix=register.name + ".",
                                   suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(new_bytes)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, register)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return {"status": "prepended", "sha256_before": old_sha,
                "sha256_after": sha256_bytes(new_bytes),
                "bytes_before": len(old), "bytes_after": len(new_bytes),
                "headers_before": len(_headers(old_text)),
                "headers_after": len(_headers(new_text))}
    finally:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
        finally:
            os.close(lock_fd)


def verify(register: Path, baseline: dict | None = None) -> dict:
    register = Path(register)
    text = register.read_text()
    headers = _headers(text)
    result = {
        "path": str(register),
        "bytes": len(text.encode()),
        "entry_headers": len(headers),
        "sha256": sha256_bytes(text.encode()),
        "nonempty": bool(text.strip()),
        "ok": bool(text.strip()) and len(headers) > 0,
    }
    if baseline:
        # historical-content verification: every entry header recorded
        # in the baseline must still be present — history cannot be
        # silently removed by any later update.
        missing = [h for h in baseline.get("entry_headers", [])
                   if h not in headers]
        result["baseline_sha256"] = baseline.get("sha256")
        result["baseline_headers"] = len(baseline.get(
            "entry_headers", []))
        result["missing_baseline_headers"] = missing
        result["ok"] = result["ok"] and not missing
    return result


def make_baseline(register: Path) -> dict:
    """Record the current register's sha256 + full entry-header list.
    Store this JSON; later `verify --baseline` proves no recorded
    history was lost."""
    register = Path(register)
    text = register.read_text()
    return {
        "kind": "progress_register_baseline",
        "path": str(register),
        "sha256": sha256_bytes(text.encode()),
        "entry_headers": _headers(text),
        "entry_header_count": len(_headers(text)),
        "generated_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(),
    }


def _load_json(path):
    return json.loads(Path(path).read_text())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("prepend")
    sp.add_argument("register")
    sp.add_argument("entry_file")
    sp.add_argument("--expect-sha256", default=None)
    sp.add_argument("--expect-head", default=None,
                    help="require the containing git worktree HEAD to "
                         "equal this SHA (cross-workspace concurrency)")
    sp.add_argument("--lock-timeout", type=float, default=10.0)
    sp = sub.add_parser("verify")
    sp.add_argument("register")
    sp.add_argument("--baseline", default=None,
                    help="baseline JSON from `baseline` subcommand; "
                         "verify every recorded header survives")
    sp = sub.add_parser("baseline")
    sp.add_argument("register")
    a = ap.parse_args()
    if a.cmd == "baseline":
        print(json.dumps(make_baseline(Path(a.register)), indent=1))
        return 0
    if a.cmd == "verify":
        baseline = _load_json(a.baseline) if a.baseline else None
        print(json.dumps(verify(Path(a.register), baseline), indent=1))
        return 0
    entry = Path(a.entry_file).read_text()
    try:
        result = prepend(Path(a.register), entry,
                         expect_sha256=a.expect_sha256,
                         expect_head=a.expect_head,
                         lock_timeout=a.lock_timeout)
    except (ValueError, TimeoutError) as e:
        print(json.dumps({"status": "refused", "error": str(e)},
                         indent=1))
        return 2
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
