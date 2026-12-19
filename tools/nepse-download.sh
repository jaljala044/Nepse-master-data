#!/bin/bash
# Owner Mac: download authorized evidence directly to the external archive.
set -euo pipefail
root='/Volumes/Untitled 2/Evidence proof /Desktop/'
if [[ $# != 2 ]]; then
  echo "Usage: bash tools/nepse-download.sh HTTPS_URL FILENAME" >&2
  exit 2
fi
url="$1"
name="$2"
case "$url" in https://*) ;; *) echo "HTTPS URL required" >&2; exit 2;; esac
case "$name" in ''|.|..|.*|*/*|*\\*|*$'\n'*|*$'\r'*)
  echo "A single non-hidden filename is required" >&2; exit 2;;
esac
if [[ ! -d "$root" || ! -w "$root" ]]; then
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
curl -q --proto '=https' --proto-redir '=https' --fail --location \
  --silent --show-error --output "$tmpdir/payload" -- "$url"
[[ -s "$tmpdir/payload" ]] || { echo "Empty response; not published" >&2; exit 1; }
digest="$(shasum -a 256 "$tmpdir/payload")"
# Never replace an existing destination, including one created during transfer.
mv -n "$tmpdir/payload" "$target"
if [[ -e "$tmpdir/payload" ]]; then
  echo "Destination appeared during download; existing file preserved" >&2
  exit 1
fi
printf 'SHA256: %s\nFile: %s\n' "${digest%% *}" "$target"
