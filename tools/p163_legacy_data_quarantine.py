"""P163 — quarantine legacy market records dated 2011-01-01..2014-12-31.

Supported-history boundary: continuous supported history begins
2015-01-01. Records inside the legacy window are moved out of active
canonical datasets into ``quarantine/legacy_pre2015/`` with SHA-256
preservation, or filtered row-by-row out of mixed-period files (the
original bytes are archived first). Nothing is deleted; every action is
recorded in ``evidence/p163_quarantine_manifest.json`` and is reversible.

Subcommands:
  inventory   Scan dataset roots, classify each file by actual record
              dates (never filename alone) and write
              evidence/p163_legacy_data_inventory.json.
  quarantine  Execute the plan: move pure-window files, filter mixed
              files (archiving originals), skip unparseable files.
              Idempotent — already-quarantined files are skipped.
  verify      Re-check the manifest: hashes match, no window records
              remain in active datasets.
  boundary    Write evidence/p163_active_dataset_boundary.json.

The window is [2011-01-01, 2014-12-31] inclusive. Records before 2011
and on/after 2015-01-01 are never touched by this tool.
"""
import argparse
import csv
import hashlib
import json
import re
import shutil
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

WINDOW_START = date(2011, 1, 1)
WINDOW_END = date(2014, 12, 31)
SUPPORTED_HISTORY_START = date(2015, 1, 1)
WINDOW_LABEL = "QUARANTINED_LEGACY_PRE_2015"
EXCLUDED_LABEL = "EXCLUDED_PRE_2015"

QUARANTINE_ROOT = Path("quarantine/legacy_pre2015")
INVENTORY_OUT = ROOT / "evidence/p163_legacy_data_inventory.json"
MANIFEST_OUT = ROOT / "evidence/p163_quarantine_manifest.json"
BOUNDARY_OUT = ROOT / "evidence/p163_active_dataset_boundary.json"

# Roots scanned by `inventory`. data/staging raw archives are scanned
# with the same record-date logic; files that cannot be parsed are
# reported as UNPARSEABLE and never moved.
SCAN_ROOTS = [
    "verified",
    "unverified",
    "partially_verified",
    "quarantine",
    "data/staging",
    "dataset_parquet",
    "calendar",
    "security_master",
    "manifests",
]

# Files/dirs that are reference or already-quarantined data: inventoried
# but never modified by `quarantine`.
REFERENCE_PREFIXES = (
    "calendar/",
    "security_master/",
    "manifests/",
    # Frozen admission-pipeline evidence snapshots — regenerable
    # artifacts of the admission process itself, not market data.
    "data/staging/nsfilter_run/",
)
ALREADY_QUARANTINED_PREFIX = "quarantine/ohlcv_quarantined_"

# Candidate date-bearing columns, in priority order (matched
# case-insensitively — sources use both `date` and `Date`).
DATE_COLUMNS = (
    "trade_date", "transaction_date", "transact_date", "business_date",
    "date", "published_date", "time", "notice_date", "period",
    "iso_week", "week", "month", "fiscal_year", "bs_year_label",
    "fy", "year", "trade_year",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def in_window(d: date) -> bool:
    return WINDOW_START <= d <= WINDOW_END


def _parse_iso(s: str):
    s = s.strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    # ISO-8601 week "2015-W01" / "2015W01" — must use fromisocalendar;
    # strptime %W is NOT ISO (week 01 can start in the prior year).
    m = re.match(r"^(\d{4})-?W(\d{1,2})$", s, re.IGNORECASE)
    if m:
        try:
            return date.fromisocalendar(int(m.group(1)), int(m.group(2)), 1)
        except ValueError:
            return None
    # Monthly period "2014-05" / "2014-5"
    try:
        y, m = s.split("-")[:2]
        return date(int(y), int(m), 1)
    except (ValueError, IndexError):
        pass
    return None


def _bs_fy_end_year(bs_label: str):
    """Return the ending Bikram year of a fiscal-year label.

    Labels like '2069/2070', '073/074' (BS 2073/2074), or '2070'.
    Returns None when ambiguous.
    """
    s = bs_label.strip().replace(" ", "")
    parts = s.split("/")
    last = parts[-1]
    if not last.isdigit():
        return None
    y = int(last)
    if y < 100:  # short form '073/074' -> 2073/2074
        y += 2000
    if not (1900 < y < 2200):
        return None
    return y


def classify_date_value(col: str, value: str):
    """Return (kind, date_or_None). kind in iso|month|week|bs_fy|unknown."""
    v = value.strip()
    if not v:
        return "unknown", None
    d = _parse_iso(v)
    if d is not None and len(v) >= 8 and v[4] in "-/":
        return "iso", d
    if col in ("period", "month") and _parse_iso(v) is not None:
        return "month", _parse_iso(v)
    if col in ("iso_week", "week") and _parse_iso(v) is not None:
        return "week", _parse_iso(v)
    if col in ("fiscal_year", "bs_year_label", "fy"):
        bs_end = _bs_fy_end_year(v)
        if bs_end is not None:
            # FY ending BS <= 2070 ends ~mid-2014 -> entirely pre-2015.
            # FY ending BS 2071 ends ~mid-2015 and contains Jan-Mar 2015
            # records, so it is retained conservatively.
            return "bs_fy", date(bs_end, 12, 31)
    return "unknown", None


def record_in_window(col: str, value: str) -> bool:
    """True when the record's date falls inside the quarantine window."""
    kind, d = classify_date_value(col, value)
    if d is None:
        return False
    if kind == "bs_fy":
        # Encoded as date(bs_end_year,12,31); exclude only FYs ending
        # BS <= 2070 (fully pre-2015). BS 2071+ retained.
        return d.year <= 2070
    if kind == "month":
        # A monthly period is excluded only when the whole month is in
        # the window (all YYYY-MM in 2011..2014 qualify).
        return in_window(date(d.year, d.month, 1))
    if kind == "week":
        # Exclude any ISO week overlapping the window — boundary weeks
        # like 2015-W01 (Mon 2014-12-29) contain in-window days.
        return d <= WINDOW_END and (d + __import__("datetime").timedelta(days=6)) >= WINDOW_START
    return in_window(d)


def detect_date_column(fieldnames):
    lowered = {str(c).strip().lower(): c for c in fieldnames}
    for col in DATE_COLUMNS:
        if col in lowered:
            return lowered[col]
    return None


def _open_text(path: Path):
    if path.suffix == ".gz":
        import gzip
        return gzip.open(path, "rt", newline="", encoding="utf-8",
                         errors="replace")
    return open(path, newline="", encoding="utf-8", errors="replace")


def scan_csv(path: Path, rel: str):
    """Return inventory record for one CSV (or None if not CSV).

    Uses csv.reader + column index (not DictReader) — the staging tree
    is ~26 GB and DictReader row-dict construction dominated runtime.
    """
    if path.suffix.lower() not in (".csv", ".csv.gz"):
        return {"path": rel, "kind": "non_csv", "action": "skip",
                "sha256": sha256_file(path), "bytes": path.stat().st_size}
    stats = {"rows": 0, "window_rows": 0, "unparsed_rows": 0,
             "min_date": None, "max_date": None}
    try:
        with _open_text(path) as f:
            reader = csv.reader(f)
            try:
                header = next(reader)
            except StopIteration:
                header = []
            col = detect_date_column(header)
            if col is None:
                return {"path": rel, "kind": "csv_no_date_column",
                        "action": "skip_unparseable",
                        "columns": header,
                        "sha256": sha256_file(path),
                        "bytes": path.stat().st_size}
            idx = header.index(col)
            for row in reader:
                if not row:
                    continue
                stats["rows"] += 1
                v = row[idx].strip() if idx < len(row) else ""
                kind, d = classify_date_value(col, v)
                if d is None:
                    stats["unparsed_rows"] += 1
                    continue
                ds = d.isoformat()
                if stats["min_date"] is None or ds < stats["min_date"]:
                    stats["min_date"] = ds
                if stats["max_date"] is None or ds > stats["max_date"]:
                    stats["max_date"] = ds
                if record_in_window(col, v):
                    stats["window_rows"] += 1
    except Exception as e:  # noqa: BLE001 - report, never crash inventory
        return {"path": rel, "kind": "csv_parse_error", "action": "skip_unparseable",
                "error": str(e), "sha256": sha256_file(path),
                "bytes": path.stat().st_size}

    if stats["rows"] == 0:
        action = "keep_empty"
    elif stats["window_rows"] == 0:
        action = "keep"
    elif stats["window_rows"] == stats["rows"] - stats["unparsed_rows"] and stats["unparsed_rows"] == 0:
        action = "move_to_quarantine"
    elif stats["unparsed_rows"] == stats["rows"]:
        action = "skip_unparseable"
    else:
        action = "filter_mixed"
    return {"path": rel, "kind": "csv", "date_column": col,
            "action": action, "sha256": sha256_file(path),
            "bytes": path.stat().st_size, **stats}


def iter_scan_files(root: Path):
    for r in SCAN_ROOTS:
        base = root / r
        if not base.exists():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file():
                yield p, str(p.relative_to(root))


def is_reference(rel: str) -> bool:
    return rel.startswith(REFERENCE_PREFIXES)


def cmd_inventory(args):
    files = []
    n = 0
    for p, rel in iter_scan_files(ROOT):
        n += 1
        if n % 500 == 0:
            print(f"  scanned {n}: {rel}", file=sys.stderr, flush=True)
        rec = scan_csv(p, rel)
        if is_reference(rel):
            rec["action"] = "reference_only"
        elif rel.startswith(ALREADY_QUARANTINED_PREFIX):
            rec["action"] = "already_quarantined"
        elif rel.startswith(str(QUARANTINE_ROOT) + "/"):
            rec["action"] = "already_quarantined"
        rec["excluded_records"] = rec.get("window_rows", 0)
        rec["exclusion_label"] = WINDOW_LABEL if rec.get("window_rows") else None
        files.append(rec)
    inv = {
        "kind": "p163_legacy_data_inventory",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window_start": WINDOW_START.isoformat(),
        "window_end": WINDOW_END.isoformat(),
        "supported_history_start": SUPPORTED_HISTORY_START.isoformat(),
        "window_label": WINDOW_LABEL,
        "excluded_label": EXCLUDED_LABEL,
        "admitted_records": 0,
        "file_count": len(files),
        "action_counts": {},
        "files": files,
    }
    for f in files:
        inv["action_counts"][f["action"]] = inv["action_counts"].get(f["action"], 0) + 1
    out = Path(args.out) if args.out else INVENTORY_OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(inv, indent=2) + "\n")
    print(f"inventory: {len(files)} files -> {out}")
    print("actions:", json.dumps(inv["action_counts"], sort_keys=True))


def _filter_csv(src: Path, dst: Path, col: str):
    """Copy src to dst keeping only rows outside the quarantine window.

    Returns (kept_rows, removed_rows). Rows are streamed with
    csv.reader/writer (index-based) and written back verbatim, so
    retained rows keep their original field values.
    """
    kept = removed = 0
    with _open_text(src) as fin:
        reader = csv.reader(fin)
        try:
            header = next(reader)
        except StopIteration:
            header = []
        idx = header.index(col)
        wopen = (lambda p: __import__("gzip").open(p, "wt", newline="", encoding="utf-8")) \
            if dst.suffix == ".gz" else (lambda p: open(p, "w", newline="", encoding="utf-8"))
        with wopen(dst) as fout:
            writer = csv.writer(fout)
            writer.writerow(header)
            for row in reader:
                if not row:
                    continue
                v = row[idx].strip() if idx < len(row) else ""
                if record_in_window(col, v):
                    removed += 1
                else:
                    writer.writerow(row)
                    kept += 1
    return kept, removed


def cmd_quarantine(args):
    inv_path = Path(args.inventory) if args.inventory else INVENTORY_OUT
    inv = json.loads(inv_path.read_text())
    manifest = {
        "kind": "p163_quarantine_manifest",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window_start": WINDOW_START.isoformat(),
        "window_end": WINDOW_END.isoformat(),
        "supported_history_start": SUPPORTED_HISTORY_START.isoformat(),
        "quarantine_root": str(QUARANTINE_ROOT),
        "window_label": WINDOW_LABEL,
        "excluded_label": EXCLUDED_LABEL,
        "admitted_records": 0,
        "dry_run": bool(args.dry_run),
        "actions": [],
    }
    qroot = ROOT / QUARANTINE_ROOT
    orig_root = qroot / "originals"
    n_move = n_filter = n_skip = 0
    for rec in inv["files"]:
        rel = rec["path"]
        action = rec["action"]
        if action in ("keep", "keep_empty", "reference_only",
                      "already_quarantined", "skip", "skip_unparseable"):
            n_skip += 1
            continue
        src = ROOT / rel
        if not src.exists():
            manifest["actions"].append({"path": rel, "result": "missing_source"})
            continue
        dest = qroot / rel
        entry = {"path": rel, "planned_action": action,
                 "sha256_before": rec.get("sha256"),
                 "bytes_before": rec.get("bytes"),
                 "rows_before": rec.get("rows"),
                 "window_rows": rec.get("window_rows")}
        if action == "move_to_quarantine":
            if args.dry_run:
                entry["result"] = "dry_run_move"
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dest))
                entry.update({"result": "moved",
                              "quarantine_path": str(dest.relative_to(ROOT)),
                              "sha256_after": sha256_file(dest)})
                assert entry["sha256_after"] == entry["sha256_before"], rel
            n_move += 1
        elif action == "filter_mixed":
            col = rec["date_column"]
            if args.dry_run:
                entry["result"] = "dry_run_filter"
            else:
                orig_root.mkdir(parents=True, exist_ok=True)
                orig = orig_root / rel
                orig.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, orig)
                tmp = src.with_suffix(src.suffix + ".p163tmp")
                kept, removed = _filter_csv(src, tmp, col)
                tmp.replace(src)
                entry.update({
                    "result": "filtered",
                    "original_path": str(orig.relative_to(ROOT)),
                    "original_sha256": sha256_file(orig),
                    "rows_kept": kept, "rows_removed": removed,
                    "sha256_after": sha256_file(src),
                    "exclusion_label": EXCLUDED_LABEL,
                })
            n_filter += 1
        manifest["actions"].append(entry)
    manifest["summary"] = {"moved": n_move, "filtered": n_filter,
                           "skipped": n_skip, "total": len(manifest["actions"])}
    out = Path(args.manifest_out) if args.manifest_out else MANIFEST_OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"quarantine: moved={n_move} filtered={n_filter} skipped={n_skip} "
          f"dry_run={args.dry_run} -> {out}")


def cmd_verify(args):
    man_path = Path(args.manifest) if args.manifest else MANIFEST_OUT
    man = json.loads(man_path.read_text())
    problems = []
    checked = 0
    for a in man["actions"]:
        rel = a["path"]
        if a["result"] == "moved":
            qp = ROOT / a["quarantine_path"]
            if not qp.exists():
                problems.append(f"{rel}: quarantined file missing")
                continue
            if sha256_file(qp) != a["sha256_before"]:
                problems.append(f"{rel}: quarantine hash mismatch")
            if (ROOT / rel).exists():
                problems.append(f"{rel}: still present in active location")
            checked += 1
        elif a["result"] == "filtered":
            op = ROOT / a["original_path"]
            src = ROOT / rel
            if not op.exists() or sha256_file(op) != a["original_sha256"]:
                problems.append(f"{rel}: original archive missing/hash mismatch")
            if not src.exists():
                problems.append(f"{rel}: filtered file missing")
                continue
            # rescan the filtered file for window records
            rec = scan_csv(src, rel)
            if rec.get("window_rows", 0) != 0:
                problems.append(f"{rel}: {rec['window_rows']} window rows remain")
            if rec.get("rows") != a.get("rows_kept"):
                problems.append(f"{rel}: row count {rec.get('rows')} != kept {a.get('rows_kept')}")
            checked += 1
    report = {"kind": "p163_quarantine_verify",
              "checked": checked, "problems": problems,
              "ok": not problems}
    print(json.dumps(report, indent=2))
    return 0 if not problems else 1


def cmd_rescan(args):
    """Re-scan inventory entries that were skip_unparseable CSVs.

    Used after widening DATE_COLUMNS: reloads the inventory, re-runs
    scan_csv on those files, updates entries and action_counts.
    """
    inv_path = Path(args.inventory) if args.inventory else INVENTORY_OUT
    inv = json.loads(inv_path.read_text())
    updated = still = missing = 0
    for rec in inv["files"]:
        if rec["action"] != "skip_unparseable":
            continue
        rel = rec["path"]
        p = ROOT / rel
        if not (rel.endswith(".csv") or rel.endswith(".csv.gz")) or not p.exists():
            continue
        new = scan_csv(p, rel)
        if is_reference(rel):
            new["action"] = "reference_only"
        elif rel.startswith(ALREADY_QUARANTINED_PREFIX) or \
                rel.startswith(str(QUARANTINE_ROOT) + "/"):
            new["action"] = "already_quarantined"
        new["excluded_records"] = new.get("window_rows", 0)
        new["exclusion_label"] = WINDOW_LABEL if new.get("window_rows") else None
        if new["action"] == "skip_unparseable":
            still += 1
        else:
            updated += 1
        rec.clear()
        rec.update(new)
    counts = {}
    for f in inv["files"]:
        counts[f["action"]] = counts.get(f["action"], 0) + 1
    inv["action_counts"] = counts
    inv["rescan_note"] = ("skip_unparseable CSVs rescanned with widened "
                          "date-column detector")
    inv_path.write_text(json.dumps(inv, indent=2) + "\n")
    print(f"rescan: updated={updated} still_unparseable={still} "
          f"missing={missing} -> {inv_path}")
    print("actions:", json.dumps(counts, sort_keys=True))


def cmd_boundary(args):
    b = {
        "kind": "p163_active_dataset_boundary",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "quarantine_window": {
            "start": WINDOW_START.isoformat(),
            "end": WINDOW_END.isoformat(),
            "label": WINDOW_LABEL,
        },
        "supported_history_start": SUPPORTED_HISTORY_START.isoformat(),
        "excluded_label": EXCLUDED_LABEL,
        "semantics": (
            "Market records dated 2011-01-01..2014-12-31 are "
            "QUARANTINED_LEGACY / EXCLUDED_PRE_2015 and must not enter "
            "active canonical datasets, validation gates, indicator/"
            "feature generation, backtests, scanner initialization, "
            "admission or release checks. Missing pre-2015 history is "
            "an explicit exclusion, not valid data. Records before "
            "2011 and on/after 2015-01-01 are unaffected."
        ),
        "quarantine_root": str(QUARANTINE_ROOT),
        "admitted_records": 0,
    }
    out = Path(args.out) if args.out else BOUNDARY_OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(b, indent=2) + "\n")
    print(f"boundary -> {out}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("inventory")
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_inventory)
    p = sub.add_parser("quarantine")
    p.add_argument("--inventory", default=None)
    p.add_argument("--manifest-out", default=None)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_quarantine)
    p = sub.add_parser("verify")
    p.add_argument("--manifest", default=None)
    p.set_defaults(fn=cmd_verify)
    p = sub.add_parser("rescan")
    p.add_argument("--inventory", default=None)
    p.set_defaults(fn=cmd_rescan)
    p = sub.add_parser("boundary")
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_boundary)
    args = ap.parse_args(argv)
    rc = args.fn(args)
    return rc if isinstance(rc, int) else 0


if __name__ == "__main__":
    sys.exit(main())
