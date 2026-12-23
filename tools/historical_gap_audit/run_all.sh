#!/usr/bin/env bash
# Reproduce the historical gap audit end-to-end.
# Prerequisites: see REPRODUCE.md (git-show input extraction + local paths).
# Step 1 verifies the immutable committed snapshot (incl. SHA256SUMS.txt).
# Step 2 regenerates successor outputs into a separate directory; the
# original snapshot under evidence/historical_gap_audit_2026-12-07 is
# never overwritten.
set -euo pipefail
cd "$(dirname "$0")/../.."
echo "=== verify original snapshot ==="
python3 -m unittest test_historical_gap_audit -v
echo "=== regenerate successor outputs ==="
export HGA_OUTPUT="$PWD/evidence/historical_gap_audit_2026-12-07_regenerated"
for s in inventory_audit calendar_audit floorsheet_audit ohlcv_turnover_audit supplementary_audit report_audit; do
  echo "=== $s ==="
  python3 "tools/historical_gap_audit/$s.py"
done
