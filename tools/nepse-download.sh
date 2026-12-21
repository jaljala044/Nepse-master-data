#!/bin/bash
# Owner Mac: download authorized evidence directly to the external archive.
set -euo pipefail
volume='/Volumes/Untitled 2'
root="$volume/Evidence proof /Desktop/"
# Validate the physical mount and publish by exact, exclusive rename.
archive_guard() {
  python3 - "$volume" "$root" "$@" <<'PY_GUARD'
import ctypes
import os
import pathlib
import sys

volume, root = map(pathlib.Path, sys.argv[1:3])
try:
    if sys.platform == "darwin":
        import plistlib
        import subprocess
        expected_uuid = os.environ.get("NEPSE_EVIDENCE_VOLUME_UUID", "").strip().upper()
        if not expected_uuid:
            raise OSError(
                "NEPSE_EVIDENCE_VOLUME_UUID must identify the owner-approved external archive")
        info = subprocess.run(
            ["diskutil", "info", "-plist", str(volume)],
            check=True, capture_output=True).stdout
        actual_uuid = str(plistlib.loads(info).get("VolumeUUID", "")).strip().upper()
        if not actual_uuid or actual_uuid != expected_uuid:
            raise OSError("mounted archive volume UUID does not match owner-approved identity")
    if (not os.path.ismount(volume) or volume.resolve(strict=True) != volume
            or root.resolve(strict=True) != root
            or not root.is_dir() or not os.access(root, os.W_OK)
            or root.stat().st_dev != volume.stat().st_dev):
        raise OSError("designated archive is not on the mounted volume")
    if len(sys.argv) == 5:
        source, target = map(pathlib.Path, sys.argv[3:5])
        if (target.parent != root or source.parent.parent != root
                or source.resolve(strict=True) != source or not source.is_file()):
            raise OSError("invalid publication paths")
        libc = ctypes.CDLL(None, use_errno=True)
        if sys.platform == "darwin":
            rename = libc.renamex_np
            rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
            result = rename(os.fsencode(source), os.fsencode(target), 4)  # RENAME_EXCL
        elif sys.platform.startswith("linux"):
            rename = libc.renameat2
            rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
            result = rename(-100, os.fsencode(source), -100, os.fsencode(target), 1)  # RENAME_NOREPLACE
        else:
            raise OSError("exclusive rename is not supported on this platform")
        if result != 0:
            raise OSError(ctypes.get_errno(), "exclusive publication failed")
    elif len(sys.argv) != 3:
        raise ValueError("invalid archive guard invocation")
except (OSError, ValueError, AttributeError) as exc:
    print(f"Owner archive guard: {exc}", file=sys.stderr)
    sys.exit(1)
PY_GUARD
}
if [[ $# != 2 ]]; then
  echo "Usage: bash tools/nepse-download.sh HTTPS_URL FILENAME" >&2
  exit 2
fi
url="$1"
name="$2"
case "$url" in https://*) ;; *) echo "HTTPS URL required" >&2; exit 2;; esac
case "$name" in ''|.|..|.*|*/*|*\\*|*$'\n'*|*$'\r'*)
  echo "A single non-hidden filename is required" >&2
  exit 2
;;
esac
if ! archive_guard; then
  echo "Owner evidence archive is unavailable; no download attempted" >&2
  exit 1
fi
target="${root%/}/$name"
if [[ -e "$target" || -L "$target" ]]; then
  echo "Destination already exists; compare existing evidence before collecting again" >&2
  exit 1
fi
# Temporary payload stays on the same external volume, never in Downloads.
tmpdir="$(mktemp -d "${root%/}/.nepse-download.XXXXXXXX")"
trap 'rm -f -- "$tmpdir/payload"; rmdir -- "$tmpdir"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
# curl --fail does not reject a terminal 3xx response without a redirect target.
# Require the final response status to be 2xx before any evidence is published.
status="$(curl -q --proto '=https' --proto-redir '=https' --fail --location \
  --silent --show-error --output "$tmpdir/payload" -w '%{http_code}' -- "$url")"
[[ "$status" =~ ^2[0-9][0-9]$ ]] || {
  echo "Unexpected HTTP status $status; not published" >&2
  exit 1
}
[[ -s "$tmpdir/payload" ]] || { echo "Empty response; not published" >&2; exit 1; }
digest="$(shasum -a 256 "$tmpdir/payload")"
# Never replace an existing destination, including one created during transfer.
archive_guard "$tmpdir/payload" "$target"
# Report success only after exact-file readback.
[[ -f "$target" && ! -L "$target" ]] || { echo "Published file unavailable" >&2; exit 1; }
actual="$(shasum -a 256 "$target")"
[[ "${actual%% *}" = "${digest%% *}" ]] || { echo "Published digest mismatch" >&2; exit 1; }
printf 'SHA256: %s\nFile: %s\n' "${digest%% *}" "$target"
