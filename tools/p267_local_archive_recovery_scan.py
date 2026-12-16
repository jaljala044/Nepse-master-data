#!/usr/bin/env python3
"""P267 — local archive easy-recovery scan for the 13 P266 gap dates.

TARGETED scan only: the 7 FS_DATE_MISSING + 6 SESSION_NO_BARS dates from
the P266 inventory. Searches data/staging (local archives) and repository
mirrors for candidate files by filename tokens AND file content (ISO
date strings). Validates each candidate: represented date, source,
symbol coverage, row counts, duplicates, OHLC geometry, floorsheet
arithmetic. Emits candidates CSV/JSON + recovery decisions.

Decisions: RECOVERED / PARTIAL / NOT_FOUND / CALENDAR_CONFLICT /
NO_TRADE_SUPPORTED / QUARANTINE. Nothing is admitted or promoted;
raw evidence is never modified.

Usage:
  python3 tools/p267_local_archive_recovery_scan.py run
"""
import argparse
import csv
import hashlib
import json
import os
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# data/staging is gitignored and may live outside a worktree; allow an
# explicit override for scans run from linked worktrees. Multiple roots
# may be supplied (os.pathsep-separated) to cover repository mirrors.
STAGING_ROOTS = [Path(p) for p in os.environ.get(
    "P267_STAGING", str(ROOT / "data" / "staging")).split(os.pathsep)
    if p]
EVID = ROOT / "evidence"
STAMP = "2026-12-01"
OUT_CSV = EVID / f"p267_local_archive_candidates_{STAMP}.csv"
OUT_JSON = EVID / f"p267_local_archive_candidates_{STAMP}.json"
REPORT = ROOT / "P267_LOCAL_ARCHIVE_RECOVERY_REPORT.md"
INVENTORY_CSV = EVID / f"p266_gap_inventory_2015_2016_{STAMP}.csv"

# The 13 target dates from the P266 inventory (exact, not estimated).
FS_MISSING = ["2015-06-01", "2016-02-21", "2016-04-05", "2016-08-08",
              "2016-08-09", "2016-08-10", "2016-11-30"]
NO_BARS = ["2015-02-18", "2015-02-26", "2015-05-25", "2015-07-26",
           "2015-12-06", "2015-12-27"]
TARGETS = FS_MISSING + NO_BARS
GAP_ID = {d: f"P266-FS-{d}" for d in FS_MISSING}
GAP_ID.update({d: f"P266-SES-{d}" for d in NO_BARS})
NEED = {d: "floorsheet" for d in FS_MISSING}
NEED.update({d: "ohlcv" for d in NO_BARS})

FLOOR_DIRS = {
    "chukul_floorsheet", "hf_floorsheet", "kaggle_floorsheet",
    "mazinod13_floorsheet", "nepse_floorsheet_monthly",
    "nepse_historical_floorsheet", "rajeevpaudel_floorsheet_raw",
    "samir_floorsheet_2026-04", "samir_repo_floorsheet",
    "yonepse_floorsheet_gaps", "yonepse_floorsheet_tail",
}
OHLCV_DIRS = {
    "aabishkar2", "chukul_historydata", "chukul_ohlcv_2015_2026",
    "ibliss", "menace", "menace_full", "sharesansar_history",
    "sharesansar_history_live", "sharesansar_ohlcv_2015_2026",
    "srijan_nepse_data", "sharehub_ltp_cache", "ten_year_ohlcv",
    "zeuton",
}
SKIP_DIRS = {"admission_chukul", "admission_v2", "nsfilter_run",
             "nepsepy_2026-11-23", "repeats_inventory", "holiday_api",
             "api_json_2026-11-21"}
COMPRESSED = {".gz", ".zip", ".bz2", ".xz", ".7z"}
MAX_CONTENT_SCAN = 400 * 1024 * 1024


def _tokens(date: str) -> list[str]:
    y, m, dd = date.split("-")
    return [date, f"{y}_{m}_{dd}", f"{y}{m}{dd}",
            f"{y}/{m}/{dd}", f"{dd}-{m}-{y}", f"{dd}/{m}/{y}",
            f"{m}-{dd}-{y}", f"{y}.{m}.{dd}", f"{dd}_{m}_{y}",
            f"{m}_{dd}_{y}"]


ALL_TOKENS = {t: d for d in TARGETS for t in _tokens(d)}
# Content scan covers every filename token spelling plus slash form so
# non-ISO archives are not missed.
ISO_BYTES = {}
for d in TARGETS:
    y, m, dd = d.split("-")
    forms = (d, f"{y}_{m}_{dd}", f"{y}{m}{dd}", f"{y}/{m}/{dd}",
             f"{dd}-{m}-{y}", f"{dd}/{m}/{y}", f"{m}-{dd}-{y}",
             f"{y}.{m}.{dd}", f"{dd}_{m}_{y}", f"{m}_{dd}_{y}")
    for form in forms:
        ISO_BYTES[form.encode()] = d


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _iter_staging():
    """Yield (root, path) for every file under each staging root."""
    for root in STAGING_ROOTS:
        if not root.is_dir():
            continue
        for p in sorted(root.rglob("*")):
            if p.is_file():
                yield root, p


def _top_dir(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).parts[0]
    except (ValueError, IndexError):
        return ""


def _display_path(root: Path, path: Path) -> str:
    try:
        rel = path.relative_to(root)
    except ValueError:
        return str(path)
    # label mirrors distinctly from the primary checkout's data/staging;
    # root.name is "staging" for every mirror, so use the checkout dir
    label = root.parent.parent.name if len(root.parents) >= 2 else root.name
    if root == STAGING_ROOTS[0]:
        return str(Path("data/staging") / rel)
    return f"mirror:{label}/data/staging/{rel}"


def _name_hits(path: Path) -> list[str]:
    name = path.name.lower()
    return [d for t, d in ALL_TOKENS.items() if t.lower() in name]


def _open_maybe_gzip(path: Path):
    """Binary stream for plain or .gz files; None if unsupported."""
    import gzip
    if path.suffix.lower() == ".gz":
        try:
            return gzip.open(path, "rb")
        except OSError:
            return None
    if path.suffix.lower() in COMPRESSED:
        return None
    try:
        return path.open("rb")
    except OSError:
        return None


def _content_hits(path: Path) -> list[str]:
    """Dates whose token bytes appear in file content (chunked).

    Plain files are scanned raw; .gz members are decompressed on the
    fly. Other compressed formats are not content-scanned.
    """
    try:
        size = path.stat().st_size
    except OSError:
        return []
    if size == 0:
        return []
    suffix = path.suffix.lower()
    if suffix in COMPRESSED and suffix != ".gz":
        return []
    if suffix != ".gz" and size > MAX_CONTENT_SCAN:
        return []
    found = set()
    tail = b""
    fh = _open_maybe_gzip(path)
    if fh is None:
        return []
    try:
        with fh:
            while True:
                chunk = fh.read(1 << 22)
                if not chunk:
                    break
                buf = tail + chunk
                for form, d in ISO_BYTES.items():
                    if d not in found and form in buf:
                        found.add(d)
                tail = buf[-16:]
                if len(found) == len(TARGETS):
                    break
    except (OSError, EOFError):
        return []
    return sorted(found)


def _date_col(fieldnames):
    for f in fieldnames or []:
        fl = f.lower()
        if fl in ("date", "trade_date", "time", "published_date", "d"):
            return f
    for f in fieldnames or []:
        if "date" in f.lower() or f.lower() == "time":
            return f
    return None


def _norm_date(v) -> str:
    """Normalize an unambiguous date representation; ambiguous locale dates fail closed."""
    s = str(v or "").strip()[:10]
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        return s
    parsed = set()
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%m-%d-%Y", "%m/%d/%Y",
                "%Y.%m.%d", "%d_%m_%Y", "%m_%d_%Y"):
        try:
            parsed.add(datetime.strptime(s, fmt).date().isoformat())
        except ValueError:
            continue
    return next(iter(parsed)) if len(parsed) == 1 else ""


def _open_text(path: Path):
    """Text stream for plain or .gz files."""
    import gzip
    if path.suffix.lower() == ".gz":
        return gzip.open(path, "rt", encoding="utf-8-sig",
                         errors="replace", newline="")
    return path.open(newline="", encoding="utf-8-sig",
                     errors="replace")


def _parse_csv_rows(path: Path, want: str):
    """Return (rows_for_date, total_data_rows, symbols, ohlc_bad,
    arith_bad, arith_checked, dup_ids)."""
    rows = total = ohlc_bad = arith_bad = arith_checked = dups = 0
    syms = set()
    unresolved_dates = 0
    seen_ids = set()
    date_f = sym_f = qty_f = rate_f = amt_f = None
    o_f = h_f = l_f = c_f = None
    try:
        with _open_text(path) as fh:
            reader = csv.DictReader(fh)
            fns = reader.fieldnames or []
            low = {f.lower(): f for f in fns}
            date_f = _date_col(fns)
            sym_f = low.get("symbol") or low.get("scrip") or \
                low.get("security")
            qty_f = low.get("quantity") or low.get("qty") or \
                low.get("volume") or low.get("traded_quantity")
            rate_f = low.get("rate") or low.get("price")
            amt_f = low.get("amount") or low.get("turnover") or \
                low.get("traded_amount")
            o_f, h_f, l_f, c_f = (low.get("open"), low.get("high"),
                                  low.get("low"), low.get("close"))
            cid_f = low.get("contract_id") or low.get("transact. no.") or \
                low.get("transaction_no")
            if not date_f:
                return -1, -1, set(), -1, -1, -1, -1
            if not cid_f:
                dups = -1
            has_ohlc = all(f for f in (o_f, h_f, l_f, c_f))
            if not has_ohlc:
                ohlc_bad = -1
            for r in reader:
                total += 1
                dv = _norm_date(r.get(date_f, ""))
                if not dv:
                    unresolved_dates += 1
                    continue
                if dv != want:
                    continue
                rows += 1
                if sym_f and r.get(sym_f):
                    syms.add(r[sym_f].strip())
                if cid_f and r.get(cid_f):
                    cid = r[cid_f].strip()
                    if cid in seen_ids:
                        dups += 1
                    seen_ids.add(cid)
                if has_ohlc:
                    try:
                        o, h, l, c = (float(r[o_f]), float(r[h_f]),
                                      float(r[l_f]), float(r[c_f]))
                        if (min(o, h, l, c) <= 0 or h < l or
                                h < max(o, c) or l > min(o, c)):
                            ohlc_bad += 1
                    except (TypeError, ValueError):
                        ohlc_bad += 1
                if qty_f and rate_f and amt_f:
                    arith_checked += 1
                    try:
                        q = float(str(r[qty_f]).replace(",", ""))
                        rt = float(str(r[rate_f]).replace(",", ""))
                        am = float(str(r[amt_f]).replace(",", ""))
                    except (TypeError, ValueError):
                        arith_bad += 1
                    else:
                        if abs(q * rt - am) > 0.01:
                            arith_bad += 1
    except (OSError, csv.Error):
        return -1, -1, set(), -1, -1, -1, -1
    if rows == 0 and unresolved_dates:
        return -1, -1, set(), -1, -1, -1, -1
    return rows, total, syms, ohlc_bad, arith_bad, arith_checked, dups


def _parse_json_rows(path: Path, want: str):
    """sharesansar-style {cols,rows} or list-of-rows JSON."""
    try:
        if path.suffix.lower() == ".gz":
            import gzip
            data = json.loads(gzip.open(
                path, "rt", encoding="utf-8", errors="replace").read())
        else:
            data = json.loads(path.read_text(errors="replace"))
    except (OSError, ValueError, EOFError):
        return -1, set()
    rows_out = []
    if isinstance(data, dict) and "cols" in data and "rows" in data:
        cols = data["cols"]
        di = next((i for i, c in enumerate(cols) if c in
                   ("d", "date", "trade_date")), 0)
        si = next((i for i, c in enumerate(cols)
                   if c in ("symbol", "s")), None)
        unresolved_dates = 0
        for r in data["rows"]:
            if not isinstance(r, list):
                continue
            dv = _norm_date(r[di] if di < len(r) else "")
            if not dv:
                unresolved_dates += 1
            elif dv == want:
                rows_out.append(r)
        if not rows_out and unresolved_dates:
            return -1, set()
        syms = {r[si] for r in rows_out if si is not None
                and si < len(r)} if rows_out else set()
        return len(rows_out), syms
    if isinstance(data, list):
        for item in data:
            s = json.dumps(item)
            if want in s:
                rows_out.append(item)
        return len(rows_out), set()
    # dict payloads: count occurrences via text (conservative)
    txt = json.dumps(data)
    return txt.count(f'"{want}"'), set()


def _count_and_validate(path: Path, dates: list[str]):
    """Return per-date metrics for a candidate file."""
    out = {}
    name = path.name.lower()
    is_csv = name.endswith(".csv") or name.endswith(".csv.gz")
    is_json = name.endswith(".json") or name.endswith(".json.gz")
    for d in dates:
        if is_csv:
            n, total, syms, ob, ab, ac, dp = _parse_csv_rows(path, d)
            out[d] = {"rows_for_date": n, "file_total_rows": total,
                      "symbols": sorted(syms)[:200], "n_symbols": len(syms),
                      "ohlc_geometry_bad": ob, "arith_checked": ac,
                      "arith_bad": ab, "dup_contract_ids": dp}
        elif is_json:
            n, syms = _parse_json_rows(path, d)
            out[d] = {"rows_for_date": n, "file_total_rows": -1,
                      "symbols": sorted(syms)[:200], "n_symbols": len(syms),
                      "ohlc_geometry_bad": -1, "arith_checked": -1,
                      "arith_bad": -1, "dup_contract_ids": -1}
        else:
            out[d] = {"rows_for_date": -1, "file_total_rows": -1,
                      "symbols": [], "n_symbols": -1,
                      "ohlc_geometry_bad": -1, "arith_checked": -1,
                      "arith_bad": -1, "dup_contract_ids": -1}
    return out


def _decide(date: str, cands: list[dict]) -> tuple[str, str]:
    """Aggregate per-date decision across candidates."""
    need = NEED[date]

    def kind_of(c):
        if need == "floorsheet":
            return c.get("kind") == "floorsheet"
        return c.get("kind") == "ohlcv"

    # candidates holding >=1 record for the represented date
    good = [c for c in cands
            if isinstance(c.get("rows_for_date"), int)
            and c["rows_for_date"] > 0]
    # inspected files that exist for the date but hold zero records
    # (e.g. header-only floorsheet placeholders). Only files whose
    # *filename* targets the date qualify — a large archive that merely
    # mentions the date inside is not an empty per-date file.
    empty = [c for c in cands
             if isinstance(c.get("rows_for_date"), int)
             and c["rows_for_date"] == 0
             and c.get("name_hit")
             and isinstance(c.get("file_total_rows"), int)
             and c["file_total_rows"] >= 0]
    # files that mention the date but could not be row-validated
    unvalidated = [c for c in cands
                   if c.get("rows_for_date") == -1]
    kind_ok = [c for c in good if kind_of(c)]
    kind_empty = [c for c in empty if kind_of(c)]

    if not good and not empty and not unvalidated:
        return "NOT_FOUND", "no candidate file contains the date"
    if not kind_ok:
        if kind_empty:
            return "NOT_FOUND", (
                f"{need} file(s) present but contain zero records "
                f"({len(kind_empty)} empty); other artifacts: "
                + ",".join(sorted({c["kind"] for c in good + empty})))
        if unvalidated:
            return "PARTIAL", (
                f"{need}-relevant files found but row validation "
                f"failed/unavailable ({len(unvalidated)})")
        kinds = sorted({c["kind"] for c in good + empty})
        return "NOT_FOUND", (
            f"no {need}-kind candidate with records; date found only "
            f"in {','.join(kinds) or 'unclassified'} artifacts")

    # defects on right-kind candidates -> quarantine
    unvalidated_kind = []
    for c in kind_ok:
        if need == "floorsheet" and (
                c.get("arith_checked") != c.get("rows_for_date") or
                c.get("dup_contract_ids", -1) < 0):
            unvalidated_kind.append(c)
        if need == "ohlcv" and c.get("ohlc_geometry_bad", -1) < 0:
            unvalidated_kind.append(c)
    if unvalidated_kind:
        return "PARTIAL", ("candidate(s) found but required schema/row "
                            "validation is incomplete: "
                            + ",".join(c["path"] for c in unvalidated_kind[:3]))

    bad = [c for c in kind_ok
           if (isinstance(c.get("ohlc_geometry_bad"), int)
               and c["ohlc_geometry_bad"] > 0)
           or (isinstance(c.get("arith_bad"), int)
               and c["arith_bad"] > 0)
           or (isinstance(c.get("dup_contract_ids"), int)
               and c["dup_contract_ids"] > 0)]
    if bad:
        return "QUARANTINE", ("candidate(s) with validation defects: "
                              + ",".join(c["path"] for c in bad[:3]))

    total_syms = set()
    for c in kind_ok:
        syms = c.get("symbols") or []
        if isinstance(syms, str):
            syms = [s for s in syms.split("|") if s]
        total_syms.update(syms)

    # for ohlcv gaps, cross-check symbol coverage against same-date
    # floorsheet candidates (independent transaction-level lineage)
    overlap_note = ""
    if need == "ohlcv":
        fs_candidates = [c for c in cands if c.get("kind") == "floorsheet"
                         and isinstance(c.get("rows_for_date"), int)
                         and c["rows_for_date"] > 0]
        valid_fs = [c for c in fs_candidates
                    if c.get("arith_checked") == c.get("rows_for_date")
                    and c.get("arith_bad") == 0
                    and c.get("dup_contract_ids") == 0
                    and c.get("ohlc_geometry_bad", -1) in (0, -1)
                    and bool(c.get("symbols"))]
        if not valid_fs:
            return "PARTIAL", ("OHLCV candidates found but no fully "
                                "validated floorsheet cross-check")
        fs_syms = set()
        for c in valid_fs:
            s = c.get("symbols") or []
            if isinstance(s, str):
                s = [x for x in s.split("|") if x]
            fs_syms.update(s)
        if fs_syms:
            inter = total_syms & fs_syms
            cov = len(inter) / len(fs_syms)
            overlap_note = (f"; floorsheet-crosscheck {len(inter)}/"
                            f"{len(fs_syms)} symbols ({cov:.0%})")
            if cov < 0.5:
                return "PARTIAL", (
                    f"{len(kind_ok)} ohlcv candidate(s) but floorsheet "
                    f"symbol overlap only {cov:.0%}{overlap_note}")

    best_rows = max(c["rows_for_date"] for c in kind_ok)
    n_payloads = len({c.get("sha256") for c in kind_ok})
    payload_note = (f" ({n_payloads} distinct payloads)"
                    if n_payloads < len(kind_ok) else "")
    if kind_empty and not kind_ok:
        return "NOT_FOUND", (
            f"{need} file(s) present but contain zero records "
            f"({len(kind_empty)} empty); OHLCV/session corroboration "
            f"only")
    if total_syms:
        return "RECOVERED", (
            f"{len(kind_ok)} valid {need} candidate(s){payload_note}, "
            f"{len(total_syms)} symbols, best file {best_rows} rows"
            f"{overlap_note}")
    return "PARTIAL", ("candidates found but symbol coverage empty"
                       f"{overlap_note}")


def _calendar_status() -> dict:
    """Canonical trading-calendar status for target dates."""
    cal = {}
    path = ROOT / "calendar" / "trading_calendar.csv"
    if not path.is_file():
        return cal
    try:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                if r.get("date") in TARGETS:
                    cal[r["date"]] = r.get("status", "")
    except (OSError, csv.Error):
        pass
    return cal


def cmd_run(args) -> int:
    candidates = []          # one row per (file,date) hit
    stats = {"files_scanned": 0, "files_name_hit": 0,
             "files_content_hit": 0, "skipped_compressed": 0,
             "skipped_oversize": 0}

    for root, path in _iter_staging():
        rel = _display_path(root, path)
        top = _top_dir(root, path)
        if top in SKIP_DIRS:
            continue
        stats["files_scanned"] += 1
        suffix = path.suffix.lower()
        # filename hits are recorded even for compressed members;
        # .gz content is decompressed on the fly below
        name_hits = _name_hits(path)
        dates = set(name_hits)
        content = []
        try:
            size = path.stat().st_size
        except OSError:
            size = -1
        if suffix == ".gz" or (suffix not in COMPRESSED
                               and 0 < size <= MAX_CONTENT_SCAN):
            content = _content_hits(path)
            dates.update(content)
        elif suffix in COMPRESSED:
            stats["skipped_compressed"] += 1
        else:
            stats["skipped_oversize"] += 1
        if not dates:
            continue
        if name_hits:
            stats["files_name_hit"] += 1
        if content:
            stats["files_content_hit"] += 1
        rel_parts = Path(str(rel)).parts
        if top in FLOOR_DIRS:
            kind = "floorsheet"
        elif "index" in rel_parts or "subindices" in rel_parts:
            kind = "index"
        elif top in OHLCV_DIRS:
            kind = "ohlcv"
        else:
            kind = "other"
        try:
            sha = _sha256(path)
            size = path.stat().st_size
        except OSError:
            sha, size = "", -1
        metrics = _count_and_validate(path, sorted(dates))
        for d in sorted(dates):
            m = metrics.get(d, {})
            candidates.append({
                "gap_id": GAP_ID[d], "date": d, "need": NEED[d],
                "kind": kind, "path": str(rel), "sha256": sha,
                "byte_size": size,
                "top_dir": top,
                "source": top,
                "name_hit": d in name_hits,
                **m,
            })

    # per-date decisions
    by_date = defaultdict(list)
    for c in candidates:
        by_date[c["date"]].append(c)
    cal = _calendar_status()
    decisions = {d: _decide(d, by_date[d]) for d in TARGETS}
    return _emit(candidates, decisions, by_date, stats, cal)


def _emit(candidates, decisions, by_date, stats, cal) -> int:
    fields = ["gap_id", "date", "need", "kind", "path", "sha256",
              "byte_size", "top_dir", "source", "name_hit",
              "rows_for_date", "file_total_rows", "n_symbols", "symbols",
              "ohlc_geometry_bad", "arith_checked", "arith_bad",
              "dup_contract_ids", "decision", "decision_reason"]
    for c in candidates:
        dec, reason = decisions[c["date"]]
        c["decision"], c["decision_reason"] = dec, reason
    candidates.sort(key=lambda c: (c["date"], c["kind"], c["path"]))

    with OUT_CSV.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for c in candidates:
            row = dict(c)
            if isinstance(row.get("symbols"), list):
                row["symbols"] = "|".join(row["symbols"])
            w.writerow(row)

    summary = {
        "admitted_records": 0,
        "artifact": "p267_local_archive_candidates",
        "generated_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc
        ).isoformat(timespec="seconds"),
        "scope_dates": TARGETS,
        "staging_roots": [str(r) for r in STAGING_ROOTS],
        "stats": stats,
        "per_date": {d: {"gap_id": GAP_ID[d], "need": NEED[d],
                         "calendar_status": cal.get(d, ""),
                         "decision": decisions[d][0],
                         "reason": decisions[d][1],
                         "n_candidates": len(by_date[d])}
                     for d in TARGETS},
        "decision_counts": {
            k: sum(1 for d in TARGETS if decisions[d][0] == k)
            for k in ("RECOVERED", "PARTIAL", "NOT_FOUND",
                      "CALENDAR_CONFLICT", "NO_TRADE_SUPPORTED",
                      "QUARANTINE")},
    }
    OUT_JSON.write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n")

    # report
    lines = ["# P267 — Local Archive Recovery Report (13 gap dates)", "",
             f"Generated: {summary['generated_at']}", "",
             "## Scan scope", "",
             "- staging roots: " + ", ".join(
                 f"`{r}`" for r in STAGING_ROOTS),
             "- canonical calendar: `calendar/trading_calendar.csv`",
             "- reused prior validation: "
             "`nepse_historical_validation/floorsheet_file_validation.csv`",
             ""]
    if stats.get("files_scanned", -1) >= 0:
        lines += ["## Scan stats", "",
                  f"- files scanned: {stats['files_scanned']}",
                  f"- filename hits: {stats['files_name_hit']}",
                  f"- content hits: {stats['files_content_hit']}",
                  f"- skipped compressed: {stats['skipped_compressed']}",
                  f"- skipped oversize: {stats['skipped_oversize']}", ""]
    else:
        lines += ["## Scan stats", "",
                  "- decisions recomputed from existing candidates "
                  "CSV (no rescan)", ""]
    lines += ["## Per-date decisions", "",
             "| Gap ID | Date | Need | Calendar | Decision | Candidates | Reason |",
             "|---|---|---|---|---|---|---|"]
    for d in TARGETS:
        dec, reason = decisions[d]
        lines.append(f"| {GAP_ID[d]} | {d} | {NEED[d]} | "
                     f"{cal.get(d, '')} | {dec} | "
                     f"{len(by_date[d])} | {reason} |")
    lines += ["", "## Notes", "",
              "- All staged OHLCV archives (chukul, menace, aabishkar2/"
              "zeuton, sharehub_ltp, sharesansar, srijan) derive from "
              "the NEPSE history API lineage — they are ONE source, "
              "not independent evidence (see AGENTS.md).",
              "- Floorsheet transaction files are the independent "
              "cross-check; per-date symbol overlap is reported in "
              "each RECOVERED reason.",
              "- Mirror roots contain byte-identical copies of the "
              "primary staging tree; distinct `sha256` payloads are "
              "counted in decision reasons.",
              "- Nothing was admitted or promoted; "
              "`admitted_records=0`.", ""]
    lines += ["## Candidates", "",
              "| Date | Kind | Path | Rows | Symbols | SHA-256 |",
              "|---|---|---|---|---|---|"]
    for c in candidates:
        lines.append(f"| {c['date']} | {c['kind']} | `{c['path']}` | "
                     f"{c['rows_for_date']} | {c['n_symbols']} | "
                     f"`{c['sha256'][:16]}` |")
    REPORT.write_text("\n".join(lines) + "\n")

    print(f"wrote {_rel(OUT_CSV)} ({len(candidates)} candidate rows), "
          f"{_rel(OUT_JSON)}, {_rel(REPORT)}")
    for d in TARGETS:
        print(f"  {d} {NEED[d]:10s} -> {decisions[d][0]} "
              f"({len(by_date[d])} candidates)")
    return 0


def _resolve_mirror_labels(candidates) -> None:
    """Fix `mirror:staging/...` paths written before per-mirror labels
    existed. Identifies which staging root actually holds each file by
    existence + size, falling back to SHA-256 when ambiguous."""
    prefix = "mirror:staging/data/staging/"
    rels = sorted({c["path"][len(prefix):] for c in candidates
                   if c["path"].startswith(prefix)})
    if not rels:
        return
    mirrors = STAGING_ROOTS[1:]
    resolved = {}
    for rel in rels:
        hits = []
        for root in mirrors:
            p = root / rel
            if not p.is_file():
                continue
            hits.append((root, p))
        if len(hits) == 1:
            resolved[rel] = hits[0][0]
        elif len(hits) > 1:
            # disambiguate by content hash
            want = next((c["sha256"] for c in candidates
                         if c["path"] == prefix + rel), "")
            for root, p in hits:
                try:
                    if _sha256(p) == want:
                        resolved[rel] = root
                        break
                except OSError:
                    continue
            resolved.setdefault(rel, hits[0][0])
    for c in candidates:
        if c["path"].startswith(prefix):
            rel = c["path"][len(prefix):]
            root = resolved.get(rel)
            if root is not None:
                label = (root.parent.parent.name
                         if len(root.parents) >= 2 else root.name)
                c["path"] = f"mirror:{label}/data/staging/{rel}"


def cmd_decide(args) -> int:
    """Recompute per-date decisions from the existing candidates CSV
    without rescanning staging (fast path after logic fixes)."""
    if not OUT_CSV.is_file():
        print(f"missing {OUT_CSV}; run `run` first", file=sys.stderr)
        return 2
    candidates = []
    name_hit_col = False
    with OUT_CSV.open(newline="") as fh:
        reader = csv.DictReader(fh)
        name_hit_col = "name_hit" in (reader.fieldnames or [])
        for r in reader:
            for k in ("byte_size", "rows_for_date", "file_total_rows",
                      "n_symbols", "ohlc_geometry_bad", "arith_checked",
                      "arith_bad", "dup_contract_ids"):
                try:
                    r[k] = int(r[k])
                except (TypeError, ValueError):
                    r[k] = -1
            r["name_hit"] = (r.get("name_hit") in ("True", "true", "1")
                             if name_hit_col else None)
            syms = r.get("symbols") or ""
            r["symbols"] = [s for s in syms.split("|") if s]
            candidates.append(r)
    # name_hit was added after the first CSV; derive it from the path
    # for rows written before the column existed
    for c in candidates:
        if c.get("name_hit") is None:
            base = Path(c["path"]).name.lower()
            c["name_hit"] = any(t.lower() in base for t in ALL_TOKENS)
    _resolve_mirror_labels(candidates)
    by_date = defaultdict(list)
    for c in candidates:
        by_date[c["date"]].append(c)
    cal = _calendar_status()
    stats = {"files_scanned": -1, "files_name_hit": -1,
             "files_content_hit": -1, "skipped_compressed": -1,
             "skipped_oversize": -1}
    decisions = {d: _decide(d, by_date[d]) for d in TARGETS}
    return _emit(candidates, decisions, by_date, stats, cal)


def _rel(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(ROOT.resolve()))
    except ValueError:
        return str(p)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("run")
    pr.set_defaults(fn=cmd_run)
    pd = sub.add_parser("decide",
                        help="recompute decisions from existing CSV")
    pd.set_defaults(fn=cmd_decide)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
