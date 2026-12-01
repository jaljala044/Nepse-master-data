#!/bin/sh
# Download HF floorsheet csv.gz files listed in /tmp/hf_fs_files.txt
cd "$(dirname "$0")/.."
mkdir -p data/staging/hf_floorsheet
cat /tmp/hf_fs_files.txt | xargs -P 16 -I@ sh -c '
  f=$1; f=${f##*/}
  out="data/staging/hf_floorsheet/$f"
  [ -s "$out" ] && exit 0
  curl -gsSL --retry 3 --connect-timeout 20 "https://huggingface.co/datasets/urekmazino69/Nepse-floorsheet-and-indices/resolve/main/$1" -o "$out" || rm -f "$out"
' _ @
echo DONE
ls data/staging/hf_floorsheet | wc -l
