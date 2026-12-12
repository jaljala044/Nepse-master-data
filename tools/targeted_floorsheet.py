"""Read-only validation for exact-date historical floorsheet research."""

import re
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Trade:
    day: str
    contract: str
    symbol: str
    buyer: str
    seller: str
    qty: int
    rate: Decimal
    amount: Decimal
    timestamp: str = ""


def validate_trades(rows, day):
    seen = set()
    for trade in rows:
        if (trade.day != day or not re.fullmatch(r"[0-9]+", trade.contract)
                or not trade.contract.startswith(day.replace("-", ""))):
            raise ValueError("Contract identity does not match target date")
        if trade.contract in seen:
            raise ValueError("Duplicate contract")
        seen.add(trade.contract)
        if (not trade.buyer.isdigit() or not trade.seller.isdigit()
                or trade.qty <= 0 or not trade.rate.is_finite()
                or not trade.amount.is_finite() or trade.rate <= 0
                or trade.rate * trade.qty != trade.amount):
            raise ValueError("Invalid broker, quantity, rate or amount")


def summarize(rows):
    return {
        "transactions": len(rows),
        "volume": sum(row.qty for row in rows) if rows else None,
        "turnover": sum((row.amount for row in rows), Decimal(0)) if rows else None,
        "low": min((row.rate for row in rows), default=None),
        "high": max((row.rate for row in rows), default=None),
    }


def timestamp_extrema(rows, day):
    if not rows or any(not row.timestamp.startswith(day + " ") for row in rows):
        return None, None
    stamps = [row.timestamp for row in rows]
    if len(set(stamps)) != len(stamps):
        return None, None
    ordered = sorted(rows, key=lambda row: row.timestamp)
    return ordered[0].rate, ordered[-1].rate
