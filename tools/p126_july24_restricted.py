"""July 24 evidence read-back in a separate SQLite database, using pinned raw inputs."""
import argparse
import csv
import hashlib
import io
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from p126_missing_session_source_verification import inspect_json_floorsheet, sha256_file

DAY = "2026-07-24"
DIGESTS = (
    "b9eae6f508e4df7928d7dfe6e53865c969484e1ac9feec67ef68a5f0f296aa87",
    "d3a1b0ff4d024a185d89f8d446a35a1135313070fd73e3e9eeb99c516ed65bb3",
    "4d22e8edcf01d92cd0f89a0b33358f0399c6f3c7f47b28681d0455786acdc6e5",
    "9127458572084ac119962570b47410012333fef4181b112c69e45acfeadfe834",
)
TOTALS = (70158, 13769100, Decimal("6267226722.57"))


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read_rows(floorsheet, daily, corroboration, lookup):
    paths = (floorsheet, daily, corroboration, lookup)
    # Read each input once, hash those exact bytes, and parse those same bytes.
    # This prevents a file replacement between hashing and parsing from
    # inheriting the pinned digest.
    payloads = tuple(path.read_bytes() for path in paths)
    require(tuple(hashlib.sha256(payload).hexdigest() for payload in payloads) == DIGESTS,
            "Input SHA-256 mismatch")
    floorsheet_bytes, daily_bytes, corroboration_bytes, lookup_bytes = payloads
    inspection = inspect_json_floorsheet(floorsheet, DAY, raw_bytes=floorsheet_bytes)
    require(inspection["parse_status"] == "OK", inspection["parse_status"])
    raw = json.loads(floorsheet_bytes.decode("utf-8"), parse_float=Decimal)
    if isinstance(raw, dict):
        raw = raw["transactions"]
    compare = json.loads(corroboration_bytes.decode("utf-8"), parse_float=Decimal)
    require(compare["date"] == DAY and compare["columns"] == [
        "contractId", "stockId", "buyer", "seller", "qty", "rate", "amount", "time"
    ], "Unexpected corroboration schema or date")
    other = {str(x[0]): x for x in compare["transactions"]}
    require(len(other) == len(compare["transactions"]) == len(raw), "Corroboration count or duplicates")
    stocks = json.loads(lookup_bytes.decode("utf-8"))
    transactions = []
    totals = defaultdict(lambda: [0, 0, Decimal(0)])
    for trade in raw:
        contract, symbol = str(trade["transaction"]), trade["symbol"]
        candidate = other.get(contract)
        require(candidate is not None, "Contract missing from corroborating tape")
        fields = ("buyer", "seller", "quantity", "rate", "amount")
        values = tuple(Decimal(str(trade[field])) for field in fields)
        require(values == tuple(map(Decimal, candidate[2:7])), "Contract economics conflict")
        buyer, seller, quantity, rate, amount = values
        require(quantity * rate == amount, "Contract amount arithmetic mismatch")
        security_id = candidate[1] or None
        require(security_id is None or stocks.get(str(security_id), {}).get("symbol") == symbol,
                "Security identifier conflicts with the publisher symbol lookup")
        total = totals[symbol]
        total[0] += 1
        total[1] += int(quantity)
        total[2] += amount
        transactions.append((contract, symbol, security_id, str(buyer), str(seller),
                             int(quantity), str(rate), str(amount)))
    require(tuple(sum(parts) for parts in zip(*totals.values())) == TOTALS,
            "Floorsheet totals disagree with the official market-summary controls")

    candles = []
    stream = io.StringIO(daily_bytes.decode("utf-8-sig"), newline="")
    for row in csv.DictReader(stream, strict=True):
        symbol = row["Symbol"]
        daily_totals = [Decimal(row[k].replace(",", "")) for k in ("Trans.", "Vol", "Turnover")]
        require(daily_totals == totals.get(symbol), f"Daily market controls differ for {symbol}")
        prices = [Decimal(row[k].replace(",", "")) for k in ("Open", "High", "Low", "Close")]
        open_, high, low, close = prices
        valid = all(p.is_finite() and p > 0 for p in prices) and low <= min(open_, close) <= max(open_, close) <= high
        candles.append((symbol, *map(str, prices), int(valid), json.dumps(row, sort_keys=True)))
    require(len(candles) == len(totals) == 353 and {r[0] for r in candles} == totals.keys(),
            "Daily symbol coverage or uniqueness mismatch")
    require({row[0] for row in candles if not row[5]} == {"NBBD2085"},
            "Unexpected invalid published candle set")
    return sorted(transactions), sorted(candles)


def initialize(connection):
    connection.execute("""CREATE TABLE transactions(
        contract TEXT PRIMARY KEY, symbol TEXT NOT NULL, security_id INTEGER,
        buyer TEXT NOT NULL, seller TEXT NOT NULL, quantity INTEGER NOT NULL,
        rate TEXT NOT NULL, amount TEXT NOT NULL)""")
    connection.execute("""CREATE TABLE published_daily(
        symbol TEXT PRIMARY KEY, open TEXT, high TEXT, low TEXT, close TEXT,
        valid_geometry INTEGER NOT NULL CHECK(valid_geometry IN (0,1)), source_row TEXT NOT NULL)""")
    connection.execute("""CREATE VIEW valid_published_candles AS
        SELECT symbol, open, high, low, close FROM published_daily WHERE valid_geometry=1""")
    connection.execute("""CREATE TABLE release_scope(scope TEXT, trading_date TEXT, admitted INTEGER CHECK(admitted=0),
        production_activation INTEGER CHECK(production_activation=0), source_hashes TEXT)""")


def verify(connection, transactions, candles):
    require(connection.execute("SELECT * FROM transactions ORDER BY contract").fetchall() == transactions,
            "Transaction read-back mismatch")
    require(connection.execute("SELECT * FROM published_daily ORDER BY symbol").fetchall() == candles,
            "Daily evidence read-back mismatch")
    expected_view = [
        (row[0], row[1], row[2], row[3], row[4])
        for row in candles if row[5]
    ]
    require(connection.execute(
        "SELECT symbol, open, high, low, close FROM valid_published_candles ORDER BY symbol"
    ).fetchall() == expected_view, "Valid candle view read-back mismatch")
    require(connection.execute("SELECT * FROM release_scope").fetchall()
            == [("RESTRICTED_STAGING_ONLY", DAY, 0, 0, json.dumps(DIGESTS))], "Release scope mismatch")


def _reservation_is_confirmed_empty(database: Path, reserved):
    """Return True only when this attempt still owns a valid, empty SQLite reservation."""
    try:
        current = database.stat()
        if (current.st_dev, current.st_ino) != (reserved.st_dev, reserved.st_ino):
            return False
        with closing(sqlite3.connect(
            f"{database.resolve().as_uri()}?mode=ro", uri=True
        )) as connection:
            integrity = connection.execute("PRAGMA integrity_check").fetchone()
            tables = connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        # Any user table means initialization/commit may have become durable.
        # Preserve it; only a valid empty reservation is safe to unlink.
        return integrity == ("ok",) and not tables
    except (OSError, sqlite3.Error):
        # Uncertain durable state is never grounds for deleting the file.
        return False


def install(database, transactions, candles):
    if database.exists():
        with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as connection:
            verify(connection, transactions, candles)
        return "VERIFIED_REPLAY"
    # Reserve a new path so a concurrent run cannot replace any existing database.
    with database.open("xb"):
        pass
    reserved = database.stat()
    committed = False
    try:
        # The connection context rolls back before closing on any pre-commit
        # failure. Only after both rollback and close may this attempt's empty
        # reservation be removed, allowing a safe retry at the same path.
        with closing(sqlite3.connect(database)) as connection:
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                initialize(connection)
                connection.executemany("INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?)", transactions)
                connection.executemany("INSERT INTO published_daily VALUES (?,?,?,?,?,?,?)", candles)
                connection.execute("INSERT INTO release_scope VALUES (?,?,0,0,?)",
                                   ("RESTRICTED_STAGING_ONLY", DAY, json.dumps(DIGESTS)))
                verify(connection, transactions, candles)
            committed = True
        with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as connection:
            verify(connection, transactions, candles)
    except BaseException:
        if not committed and database.exists() and _reservation_is_confirmed_empty(database, reserved):
            database.unlink()
        raise
    return "INSTALLED_RESTRICTED_STAGING"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("floorsheet", "daily", "corroboration", "lookup", "database"):
        parser.add_argument("--" + field, type=Path, required=True)
    args = parser.parse_args()
    transactions, candles = read_rows(args.floorsheet, args.daily, args.corroboration, args.lookup)
    status = install(args.database, transactions, candles)
    held = Counter(t[1] for t in transactions if t[2] is None)
    print(json.dumps({"status": status, "date": DAY, "transactions": TOTALS[0],
                      "quantity": TOTALS[1], "turnover_npr": str(TOTALS[2]),
                      "database_sha256": sha256_file(args.database), "daily_candles": len(candles),
                      "valid_candles": sum(r[5] for r in candles), "invalid_candles_held": ["NBBD2085"],
                      "external_security_id_unavailable": dict(sorted(held.items())),
                      "admitted_records": 0, "production_activation": False}, indent=2))


if __name__ == "__main__":
    main()
