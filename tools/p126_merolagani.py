"""Collect only the 31 unresolved P126 dates from Merolagani's public Web Forms page."""
import argparse
import csv
import hashlib
import http.cookiejar
import io
import json
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal, localcontext
from html.parser import HTMLParser
from pathlib import Path

URL = "https://merolagani.com/Floorsheet.aspx"
PREFIX = "ctl00$ContentPlaceHolder1$"
DATE_FIELD = PREFIX + "txtFloorsheetDateFilter"
SEARCH = PREFIX + "lbtnSearchFloorsheet"
PAGER = PREFIX + "PagerControl1$"
DATES = (
    "2017-03-06", "2015-06-01", "2016-02-21", "2016-04-05", "2016-08-08",
    "2016-08-09", "2016-08-10", "2016-11-30", "2017-01-11", "2017-02-01",
    "2017-02-14", "2017-03-05", "2017-03-23", "2017-03-29", "2017-04-04",
    "2017-04-11", "2017-04-13", "2017-07-18", "2017-07-19", "2017-08-31",
    "2017-10-17", "2018-01-28", "2018-04-04", "2018-08-22", "2018-11-11",
    "2019-01-14", "2019-01-22", "2019-09-12", "2020-07-26", "2020-08-26", "2020-08-30",
)
PAGE_RANGE = re.compile(r"Showing\s+([\d,]+)\s*-\s*([\d,]+)\s+of\s+([\d,]+)\s+records\.\s*\[Total pages:\s*([\d,]+)\]", re.I)
MAX_RESPONSE = 5_000_000


class ValidationError(ValueError):
    pass


class ProviderBlocked(ValidationError):
    pass


class PersistedReadbackError(ValidationError):
    def __init__(self, database_status, message):
        super().__init__(message)
        self.database_status = database_status


def require(condition, message):
    if not condition:
        raise ValidationError(message)


class Page(HTMLParser):
    def __init__(self, raw):
        super().__init__(convert_charrefs=True)
        self.fields = {}
        self.lines = []
        self.rows = []
        self.row = None
        self.cell = None
        self.feed(raw.decode("utf-8-sig"))
        self.close()

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "input" and fields.get("name") and fields.get("type") in ("hidden", "text"):
            self.fields[fields["name"]] = fields.get("value", "")
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        self.lines.append(data)
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None

    def form(self, date, page):
        require("__VIEWSTATE" in self.fields and DATE_FIELD in self.fields, "Expected public form is missing")
        fields = self.fields.copy()
        fields.update({"__EVENTTARGET": SEARCH if page == 1 else PAGER + "btnPaging",
                       "__EVENTARGUMENT": "", DATE_FIELD: date.replace("-", "/")})
        if page > 1:
            fields[PAGER + "hdnCurrentPage"] = str(page)
        return fields

    def trades(self, date):
        shown = self.fields.get(DATE_FIELD, "")
        require(shown in (date, date.replace("-", "/"), date[5:7] + "/" + date[8:] + "/" + date[:4]),
                "Provider did not echo the requested date")
        prose = " ".join(self.lines)
        header = ("#", "transact. no.", "symbol", "buyer", "seller", "quantity", "rate", "amount")
        start = next((i for i, row in enumerate(self.rows) if tuple(x.lower() for x in row) == header), None)
        if "Could not find floorsheet matching the search criteria" in prose:
            require(PAGE_RANGE.search(prose) is None and start is None,
                    "No-data message conflicts with transaction data")
            return None, []
        match = PAGE_RANGE.search(prose)
        require(match is not None, "Expected pager range is missing")
        first, last, total, pages = (int(n.replace(",", "")) for n in match.groups())
        require(0 < first <= last <= total and pages > 0, "Invalid pager range")
        rows = []
        require(start is not None, "Expected transaction table is missing")
        stop = start + 1 + (last - first + 1)
        for raw in self.rows[start + 1:stop]:
            require(len(raw) == 8 and raw[0].isdigit(), "Malformed transaction row")
            serial, contract, symbol, buyer, seller, quantity, rate, amount = raw
            require(re.fullmatch(r"[0-9]{12,}", contract) and contract.startswith(date.replace("-", "")),
                    "Transaction identifier has the wrong date or format")
            require(bool(symbol) and buyer.isdigit() and seller.isdigit(), "Missing symbol or broker code")
            quantity, rate, amount = (parse_number(x) for x in (quantity, rate, amount))
            require(quantity == quantity.to_integral_value(),
                    "Quantity must be an integer")
            require(quantity <= Decimal(2**63 - 1),
                    "Quantity exceeds SQLite signed integer range")
            require(exact_product(quantity, rate) == amount,
                    "Quantity × rate differs from amount")
            rows.append((int(serial), contract, symbol, buyer, seller, int(quantity),
                         format(rate, "f"), format(amount, "f")))
        expected_count = last - first + 1
        require(len(rows) == expected_count,
                "Provider row count differs from advertised range")
        serials = sorted(row[0] for row in rows)
        require(serials[0] == first and serials[-1] == last
                and all(current == previous + 1
                        for previous, current in zip(serials, serials[1:])),
                "Missing or repeated row serials on provider page")
        require(not any(len(raw) == 8 and raw[0].isdigit() for raw in self.rows[stop:]),
                "Provider page contains more transactions than advertised")
        return (first, last, total, pages), rows


def parse_number(value):
    require(re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?", value),
            "Invalid numeric field")
    normalized = value.replace(",", "")
    require(len(normalized.replace(".", "")) <= 64,
            "Numeric field exceeds exact precision limit")
    result = Decimal(normalized)
    require(result > 0, "Nonpositive numeric field")
    return result


def exact_product(left, right):
    """Multiply finite Decimals without the process-wide context rounding them."""
    precision = len(left.as_tuple().digits) + len(right.as_tuple().digits)
    with localcontext() as context:
        context.prec = max(1, precision)
        return left * right


def exact_sum(values):
    """Sum finite Decimals exactly, with precision bounded by parsed inputs."""
    values = list(values)
    if not values:
        return Decimal(0)
    min_exponent = min(value.as_tuple().exponent for value in values)
    max_adjusted = max((value.adjusted() for value in values if value), default=0)
    precision = max(1, max_adjusted - min_exponent + 1
                    + len(str(len(values))) + 1)
    with localcontext() as context:
        context.prec = precision
        total = Decimal(0)
        for value in values:
            total += value
        return total


def gather(date, request):
    page = Page(request(None, None))
    rows = []
    first_expected = 1
    expected = None
    page_number = 1
    while True:
        page = Page(request(page.form(date, page_number), page_number))
        limits, part = page.trades(date)
        if limits is None:
            require(page_number == 1, "Historical tape stopped during pagination")
            return None
        first, last, total, pages = limits
        require(first == first_expected, "Page repeated or skipped contracts")
        if expected is None:
            expected = (total, pages)
        require(expected == (total, pages), "Provider changed the total while paging")
        rows.extend(part)
        if page_number == pages:
            require(last == total, "Final page did not cover the advertised count")
            break
        require(last < total, "Pager advertises extra pages")
        first_expected = last + 1
        page_number += 1
    require(len(rows) == len({row[1] for row in rows}) == total, "Repeated or conflicting contract identifiers")
    return [row[1:] for row in sorted(rows)]


def verify_persisted_readback(database, query, date, expected):
    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        require(connection.execute(query, (date,)).fetchall() == expected,
                "Persisted read-back mismatch")


def install(database, date, rows):
    require(database.name == "p126-merolagani-restricted.sqlite", "Use the named isolated database")
    require(not database.is_symlink(), "Refusing to follow a staging database symlink")
    require(rows, "Cannot stage an empty provider tape")
    expected = sorted((date, *row) for row in rows)
    query = "SELECT * FROM merolagani_candidates WHERE trade_date=? ORDER BY contract"
    database_status = "STAGED_SOURCE_CANDIDATE"
    with closing(sqlite3.connect(database)) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("""CREATE TABLE IF NOT EXISTS merolagani_candidates (
                trade_date TEXT NOT NULL, contract TEXT PRIMARY KEY, symbol TEXT NOT NULL,
                buyer TEXT NOT NULL, seller TEXT NOT NULL, quantity INTEGER NOT NULL,
                rate TEXT NOT NULL, amount TEXT NOT NULL)""")
            prior = connection.execute(query, (date,)).fetchall()
            if prior:
                require(prior == expected, "Existing staged session differs; preserve prior evidence")
                database_status = "VERIFIED_REPLAY"
            else:
                connection.executemany(
                    "INSERT INTO merolagani_candidates VALUES (?,?,?,?,?,?,?,?)", expected)
                require(connection.execute(query, (date,)).fetchall() == expected,
                        "Staging read-back mismatch")
    # The transaction has committed (or an existing session was verified)
    # before this independent read-only check. Preserve that fact if readback
    # fails; a failed verification is not a failed database commit.
    try:
        verify_persisted_readback(database, query, date, expected)
    except (OSError, sqlite3.Error, ValidationError) as exc:
        raise PersistedReadbackError(
            database_status, "Persisted read-back failed after database commit") from exc
    return database_status


def write_receipt(path, payload):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2)
        stream.write("\n")


def capture_target(destination, date):
    """Return a fresh immutable attempt directory, or a completed prior receipt."""
    base = destination / date
    require(not base.is_symlink(), "Capture date directory must not be a symlink")
    if not base.exists():
        base.mkdir()
        return base, None
    require(base.is_dir(), "Capture date path is not a directory")

    receipt_paths = [base / "receipt.json"]
    receipt_paths.extend(sorted(base.glob("attempt-*/receipt.json")))
    for receipt_path in receipt_paths:
        if (receipt_path.parent.is_symlink() or receipt_path.is_symlink()
                or not receipt_path.is_file()):
            continue
        try:
            prior = json.loads(receipt_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        status = prior.get("status") if isinstance(prior, dict) else None
        if status == "PROVIDER_NO_HISTORICAL_TAPE" and not prior.get("error"):
            return None, prior
        if (status in ("STAGED_SOURCE_CANDIDATE", "VERIFIED_REPLAY")
                and prior.get("database_status") in
                    ("STAGED_SOURCE_CANDIDATE", "VERIFIED_REPLAY")
                and prior.get("evidence_package_status") == "COMPLETE"
                and not prior.get("error")
                and (receipt_path.parent / "symbol_totals.csv").is_file()
                and not (receipt_path.parent / "symbol_totals.csv").is_symlink()):
            return None, prior

    attempt_numbers = []
    for child in base.iterdir():
        match = re.fullmatch(r"attempt-([0-9]{4,})", child.name)
        if match and child.is_dir() and not child.is_symlink():
            attempt_numbers.append(int(match.group(1)))
    target = base / f"attempt-{max(attempt_numbers, default=0) + 1:04d}"
    target.mkdir()
    return target, None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(
            req.full_url, code, "Redirect refused", headers, fp)


def collect(date, destination, delay):
    require(date in DATES, "Date is outside the unresolved P126 scope")
    target, prior = capture_target(destination, date)
    if prior is not None:
        return prior
    responses = []
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        NoRedirect(),
    )
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "text/html", "Referer": URL}
    receipt = {"date": date, "source_url": URL, "responses": responses,
               "capture_directory": str(target.relative_to(destination)),
               "admitted_records": 0, "database_status": "NOT_COMMITTED",
               "evidence_package_status": "INCOMPLETE"}
    status = "SOURCE_UNVERIFIED"

    def request(form, page):
        if form is not None:
            time.sleep(delay)
        encoded = None if form is None else urllib.parse.urlencode(form).encode()
        response = opener.open(urllib.request.Request(URL, data=encoded, headers=headers), timeout=25)
        with response:
            require(response.geturl() == URL, "Unexpected provider redirect")
            raw = response.read(MAX_RESPONSE + 1)
            require(len(raw) <= MAX_RESPONSE, "Provider response exceeds size limit")
        if page is not None:
            name = f"page-{page:04}.html"
            with (target / name).open("xb") as out:
                out.write(raw)
            responses.append({"file": name, "sha256": hashlib.sha256(raw).hexdigest(),
                              "http_status": response.status, "bytes": len(raw),
                              "response_date": datetime.now(timezone.utc).isoformat()})
        return raw

    try:
        rows = gather(date, request)
        if rows is None:
            status = "PROVIDER_NO_HISTORICAL_TAPE"
        else:
            database_status = install(
                destination / "p126-merolagani-restricted.sqlite", date, rows)
            receipt["database_status"] = database_status
            status = "DATABASE_STAGED_EVIDENCE_PACKAGE_INCOMPLETE"
            totals = {}
            for _, symbol, _, _, quantity, _, amount in rows:
                count, shares, value = totals.get(symbol, (0, 0, Decimal(0)))
                totals[symbol] = (
                    count + 1, shares + quantity,
                    exact_sum((value, Decimal(amount))))
            with (target / "symbol_totals.csv").open("x", newline="", encoding="utf-8") as out:
                writer = csv.writer(out)
                writer.writerow(("symbol", "contracts", "quantity", "turnover"))
                writer.writerows(
                    (symbol, count, shares, format(value, "f"))
                    for symbol, (count, shares, value) in sorted(totals.items()))
            receipt.update(
                contracts=len(rows),
                quantity=sum(row[4] for row in rows),
                turnover=str(exact_sum(Decimal(row[6]) for row in rows)),
                reconciliation="MARKET_CONTROLS_PENDING",
                evidence_package_status="COMPLETE")
            status = database_status
    except urllib.error.HTTPError as exc:
        receipt["error"] = f"HTTP {exc.code}"
        if exc.code in (401, 403, 429):
            status = "PROVIDER_ACCESS_BLOCKED"
    except PersistedReadbackError as exc:
        receipt["database_status"] = exc.database_status
        receipt["evidence_package_status"] = "INCOMPLETE"
        receipt["error"] = str(exc)
        status = "DATABASE_STAGED_EVIDENCE_PACKAGE_INCOMPLETE"
    except (OSError, ValueError, sqlite3.Error) as exc:
        receipt["error"] = str(exc)
    if (receipt.get("database_status") in
            ("STAGED_SOURCE_CANDIDATE", "VERIFIED_REPLAY")
            and receipt.get("evidence_package_status") != "COMPLETE"):
        status = "DATABASE_STAGED_EVIDENCE_PACKAGE_INCOMPLETE"
    receipt["status"] = status
    try:
        write_receipt(target / "receipt.json", receipt)
    except OSError as exc:
        receipt["status"] = "RECEIPT_WRITE_FAILED"
        receipt["receipt_write_error"] = str(exc)
        receipt["error"] = str(exc)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--date", choices=DATES, action="append")
    parser.add_argument("--delay", type=float, default=2.0)
    args = parser.parse_args()
    require(args.delay >= 2, "Allow at least two seconds between page submissions")
    args.output.mkdir(parents=True, exist_ok=True)
    for date in dict.fromkeys(args.date or DATES):
        time.sleep(args.delay)
        result = collect(date, args.output, args.delay)
        print(date, result["status"], result.get("contracts", ""), result.get("error", ""), flush=True)
        if result["status"] == "PROVIDER_ACCESS_BLOCKED":
            break


if __name__ == "__main__":
    main()
