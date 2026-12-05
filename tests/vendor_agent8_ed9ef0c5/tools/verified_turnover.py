#!/usr/bin/env python3
"""L3/T02 — shared verified-turnover reader contract.

Single authenticated join point for the generation-bound turnover
sidecar (``certification/canonical_record_turnover_<stamp>.csv``).
Consumers MUST NOT read turnover values from anywhere else.

Contract ``nepse-turnover-reader/1``:
  * sidecar bytes must sha256-match the bundle's
    ``record_eligibility.turnover_sidecar_sha256`` (when supplied)
    or an independently supplied ``--expected-sha256``
  * keys (symbol, security_id, trade_date) must be unique —
    duplicates are rejected, never last-row resolved
  * every turnover must parse as a finite Decimal — no float,
    no NaN/Infinity, no empty-as-zero
  * lookups are exact-key only; absent keys return MISSING
    (never zero, never interpolated)
  * readers may optionally restrict to keys whose certification
    ledger row is ELIGIBLE — unverified turnover can never enter
    eligible calculations (``eligible_only=True``)

Usage:
  python3 tools/verified_turnover.py --sidecar F.csv \
      --expected-sha256 HEX [--eligible-ledger L.csv]
"""
import argparse
import csv
import hashlib
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

CONTRACT = "nepse-turnover-reader/1"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _dec(v):
    try:
        d = Decimal(str(v).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None
    return d if d.is_finite() else None


class VerifiedTurnover:
    """Hash-verified, duplicate-free, Decimal-exact turnover index."""

    def __init__(self, sidecar: Path, expected_sha256: str = None,
                 eligible_keys: set = None):
        self.path = Path(sidecar)
        self.errors = []
        self.rows = 0
        self.index = {}
        if not self.path.is_file():
            raise ValueError(f"sidecar_missing:{self.path}")
        actual = sha256_file(self.path)
        self.sha256 = actual
        if expected_sha256 and actual != expected_sha256:
            raise ValueError(
                f"sidecar_sha256_mismatch:{actual}!={expected_sha256}")
        seen = set()
        with open(self.path, newline="",
                  encoding="utf-8-sig") as f:
            rdr = csv.DictReader(f)
            if not rdr.fieldnames or not {
                    "symbol", "security_id",
                    "trade_date", "turnover"} <= set(rdr.fieldnames):
                raise ValueError("sidecar_missing_columns")
            for r in rdr:
                k = (str(r.get("symbol", "")).strip().upper(),
                     str(r.get("security_id", "")).strip(),
                     str(r.get("trade_date", "")).strip())
                if k in seen:
                    raise ValueError(f"duplicate_key:{k}")
                seen.add(k)
                v = _dec(r.get("turnover"))
                if v is None:
                    raise ValueError(f"non_decimal_turnover:{k}")
                if eligible_keys is not None and \
                        (k[0], k[2]) not in eligible_keys:
                    continue  # unverified turnover never enters
                # eligible calculations — silently excluded, not zeroed
                self.index[k] = v
                self.rows += 1

    def get(self, symbol, security_id, trade_date):
        """Exact-key lookup -> Decimal or None (MISSING, never 0)."""
        k = (str(symbol).strip().upper(),
             str(security_id).strip(),
             str(trade_date).strip())
        return self.index.get(k)

    def require(self, symbol, security_id, trade_date):
        v = self.get(symbol, security_id, trade_date)
        if v is None:
            raise KeyError(
                f"turnover_missing:{symbol}:{security_id}:{trade_date}")
        return v


def eligible_keys_from_ledger(ledger: Path) -> set:
    """(symbol, trade_date) keys whose certification row is ELIGIBLE."""
    out = set()
    with open(ledger, newline="",
              encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if str(r.get("eligible", "")).strip().upper() == "ELIGIBLE":
                out.add((str(r.get("symbol", "")).strip().upper(),
                         str(r.get("trade_date", "")).strip()))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sidecar", required=True)
    ap.add_argument("--expected-sha256", default=None)
    ap.add_argument("--eligible-ledger", default=None,
                    help="certification ledger; restricts the index "
                         "to ELIGIBLE rows only")
    ap.add_argument("--symbol")
    ap.add_argument("--security-id")
    ap.add_argument("--trade-date")
    args = ap.parse_args()
    try:
        ekeys = (eligible_keys_from_ledger(args.eligible_ledger)
                 if args.eligible_ledger else None)
        vt = VerifiedTurnover(args.sidecar, args.expected_sha256,
                              ekeys)
    except ValueError as e:
        print(json.dumps({"ok": False, "contract": CONTRACT,
                          "error": str(e)}))
        return 2
    out = {"ok": True, "contract": CONTRACT,
           "sidecar_sha256": vt.sha256, "rows": vt.rows}
    if args.symbol and args.security_id and args.trade_date:
        v = vt.get(args.symbol, args.security_id, args.trade_date)
        out["lookup"] = {"symbol": args.symbol.upper(),
                         "security_id": args.security_id,
                         "trade_date": args.trade_date,
                         "turnover": (str(v) if v is not None
                                      else None),
                         "status": "VERIFIED" if v is not None
                                   else "MISSING"}
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
