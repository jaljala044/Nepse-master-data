"""P309: isolate duplicate-contract volume discrepancies in four unresolved keys.
Input CSV must have normalized columns date,symbol,contract_id,buyer,seller,quantity,rate,amount.
Never modifies source files or admits records.
"""
import argparse
import csv
import json
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path
import re

TARGETS = {
    ("2015-08-06", "KMCDB"): (4214, 4194, 79, 78),
    ("2015-08-06", "SHPC"): (9808, 9790, 261, 260),
    ("2016-06-09", "NBL"): (47511, 47011, 65, 63),
    ("2016-07-25", "HIDCL"): (45174, 45118, 248, 247),
}

NUMBER_RE = re.compile(r"^[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\\.[0-9]+)?$")


def parse_number(value):
    text = str(value).strip()
    if not NUMBER_RE.fullmatch(text):
        raise ValueError("invalid numeric grouping: " + text)
    try:
        result = Decimal(text.replace(",", ""))
    except InvalidOperation as exc:
        raise ValueError("invalid numeric value: " + text) from exc
    if not result.is_finite():
        raise ValueError("non-finite numeric value: " + text)
    return result


def reconcile(rows):
    groups = {key: [] for key in TARGETS}
    for row in rows:
        key = (row["date"], row["symbol"])
        if key in groups:
            groups[key].append(row)
    result = []
    for key, trades in groups.items():
        raw_expected, unique_expected, count, unique_count = TARGETS[key]
        seen = {}
        repeats = []
        raw_volume = 0
        for r in trades:
            cid = r["contract_id"].strip()
            q, rate, amount = (parse_number(r[name])
                              for name in ("quantity", "rate", "amount"))
            if (not cid or not r["buyer"].strip() or not r["seller"].strip()
                    or not all(v.is_finite() and v > 0 for v in (q, rate, amount))
                    or q != q.to_integral_value()
                    or Fraction(q) * Fraction(rate) != Fraction(amount)):
                raise ValueError(f"Invalid transaction {key}: {cid}")
            signature = (r["buyer"].strip(), r["seller"].strip(), q, rate, amount)
            raw_volume += int(q)
            if cid in seen:
                if seen[cid] != signature:
                    raise ValueError(f"Conflicting repeated contract {key}: {cid}")
                repeats.append({"contract_id": cid, "quantity": int(q)})
            else:
                seen[cid] = signature
        unique_volume = sum(int(v[2]) for v in seen.values())
        matched = (raw_volume, unique_volume, len(trades), len(seen)) == (
            raw_expected, unique_expected, count, unique_count)
        result.append({"date": key[0], "symbol": key[1],
                       "raw_volume": raw_volume, "unique_volume": unique_volume,
                       "rows": len(trades), "unique_contracts": len(seen),
                       "repeated_rows": repeats,
                       "status": "DUPLICATE_DELTA_RECONCILED" if matched else "HOLD",
                       "admitted_records": 0})
    return result

def read_rows(stream):
    """Accept the archived Merolagani CSV header or normalized schema."""
    reader = csv.DictReader(stream, strict=True)
    aliases = {
        "date": ("date", "Date"),
        "symbol": ("symbol", "Symbol"),
        "contract_id": ("contract_id", "Transact. No.", "transaction_no"),
        "buyer": ("buyer", "Buyer"),
        "seller": ("seller", "Seller"),
        "quantity": ("quantity", "Quantity"),
        "rate": ("rate", "Rate"),
        "amount": ("amount", "Amount"),
    }
    headers = reader.fieldnames or []
    if len(set(headers)) != len(headers):
        raise ValueError("Duplicate CSV headers")
    mapping = {}
    for field, names in aliases.items():
        matches = [name for name in names if name in headers]
        if len(matches) != 1:
            raise ValueError(f"Missing or ambiguous column: {field}")
        mapping[field] = matches[0]
    for row in reader:
        if None in row or any(row[name] is None for name in mapping.values()):
            raise ValueError("Malformed transaction row")
        normalized = {field: row[name].strip() for field, name in mapping.items()}
        for field in ("quantity", "rate", "amount"):
            parse_number(normalized[field])
        yield normalized


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, nargs="+")
    args = parser.parse_args()
    def rows():
        for path in args.csv:
            with path.open(newline="", encoding="utf-8-sig") as stream:
                yield from read_rows(stream)
    result = reconcile(rows())
    print(json.dumps(result, indent=2))
    return int(any(r["status"] == "HOLD" for r in result))

if __name__ == "__main__":
    raise SystemExit(main())
