#!/usr/bin/env bash
# Reproduce the historical gap audit end-to-end.
# Prerequisites: see REPRODUCE.md (git-show input extraction + local paths).
set -euo pipefail
cd "$(dirname "$0")/../.."
for s in inventory_audit calendar_audit floorsheet_audit ohlcv_turnover_audit supplementary_audit report_audit; do
  echo "=== $s ==="
  python3 "tools/historical_gap_audit/$s.py"
done
python3 -m unittest test_historical_gap_audit -v
