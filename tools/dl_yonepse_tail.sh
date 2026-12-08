#!/bin/sh
cd "$(dirname "$0")/.."
SHA=b7e743859b3bf4534ceedccf2dcba4d52fc55b17
mkdir -p data/staging/yonepse_floorsheet_tail
while read -r d; do
  out="data/staging/yonepse_floorsheet_tail/$d.json"
  [ -s "$out" ] && continue
  curl -gsSL --retry 3 --connect-timeout 20 \
    "https://raw.githubusercontent.com/Shubhamnpk/yonepse/$SHA/data/floor_sheet/daily/$d.json" \
    -o "$out" || rm -f "$out" &
  # limit concurrency
  while [ "$(jobs -r | wc -l)" -ge 12 ]; do sleep 1; done
done < /tmp/yonepse_tail.txt
wait
echo DONE
ls data/staging/yonepse_floorsheet_tail | wc -l
