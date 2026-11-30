#!/usr/bin/env python3
"""P131 lifecycle first-trade sweep against kaggle_floorsheet/NEPSE_data.

Contract-level first positive-volume date per eligible equity, validated
against the session calendar and independent staged OHLCV archives. Derived
evidence only: admitted_records=0, no canonical promotion.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence/p131_lifecycle_first_trade_sweep_2026-11-30"
NEPSE_DATA = ROOT / "data/staging/kaggle_floorsheet/NEPSE_data"
SECURITY_MASTER = ROOT / "security_master/security_master.csv"
CALENDAR = ROOT / "calendar/trading_calendar.csv"
ARCHIVE_START_FALLBACK = "2014-05-05"
FULL_TAPE_START = "2021-01-01"
NPT = timezone(timedelta(hours=5, minutes=45))
VERIFIED_OPEN = {"verified_open", "verified_exceptional_open"}
# Independent agreement is counted by upstream publisher lineage, not by
# repository/file count. Zeuton is treated as ShareSansar-lineage per the
# project provenance notes; the remaining archives are distinct publishers.
SOURCE_LINEAGE = {
    "chukul": "chukul_historydata",
    "srijan": "srijan_nepse_data",
    "zeuton": "sharesansar_lineage",
    "menace": "menace_unadjusted",
    "sharesansar": "sharesansar_lineage",
    "sharehub_ltp": "sharehub_nepal",
}
CONTRACT_DATE_RE = re.compile(r"^(20\d{2})(\d{2})(\d{2})")
NPT_NOTE = "Asia/Kathmandu"


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fnum(s):
    try:
        return float(str(s).replace(",", "").replace('"', "").strip())
    except Exception:
        return None


def file_date(path: Path) -> str:
    m = re.search(r"(20\d{2})[-_](\d{2})[-_](\d{2})", path.name)
    if m:
        return "-".join(m.groups())
    m = re.search(r"(20\d{2})/(\d{2})/(\d{2})", str(path))
    if m:
        return "-".join(m.groups())
    return ""


def load_targets():
    rows = list(csv.DictReader(open(SECURITY_MASTER, newline="", encoding="utf-8-sig")))
    return {r["symbol"]: r for r in rows if r.get("instrument_type") == "equity"}


def load_calendar():
    return {r["date"]: r.get("status", "") for r in csv.DictReader(open(CALENDAR, newline="", encoding="utf-8-sig"))}


def scan_nepse_data(targets, calendar):
    files = sorted(p for p in NEPSE_DATA.rglob("*.csv") if p.is_file())
    found = {}
    seen_any = {}
    seen_zero_first = {}
    manifest = []
    unknown_symbols = Counter()
    for path in files:
        fdate = file_date(path)
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        digest = sha256_bytes(raw)
        text = raw.decode("utf-8-sig", errors="replace")
        rdr = csv.reader(io.StringIO(text))
        row_count = 0
        target_hit = set()
        day_pos = defaultdict(list)
        day_seen = defaultdict(int)
        day_bad = defaultdict(int)
        try:
            header = next(rdr)
        except StopIteration:
            header = []
        for row in rdr:
            row_count += 1
            if len(row) < 9:
                continue
            sym = row[2].strip()
            if sym not in targets:
                if sym:
                    unknown_symbols[sym] += 1
                continue
            target_hit.add(sym)
            if sym in found:
                continue
            qty = fnum(row[5])
            rate = fnum(row[6])
            amount = fnum(row[7])
            contract = row[1].strip()
            row_date = row[8].strip()[:10]
            day_seen[sym] += 1
            if qty is not None and qty > 0 and rate is not None and rate > 0:
                day_pos[sym].append({
                    "contract": contract, "qty": qty, "rate": rate,
                    "amount": amount, "row_date": row_date,
                    "buyer": row[3].strip(), "seller": row[4].strip(),
                })
            else:
                day_bad[sym] += 1
        for sym, rows in day_pos.items():
            if sym in found:
                continue
            found[sym] = {
                "date": fdate, "file": path.relative_to(ROOT).as_posix(),
                "sha256": digest, "contracts": rows,
                "seen_rows": day_seen.get(sym, 0), "nonpositive_rows": day_bad.get(sym, 0),
            }
        for sym in day_seen:
            if sym not in found and sym not in seen_any:
                seen_any[sym] = fdate
            if sym not in found and sym not in day_pos and sym not in seen_zero_first:
                seen_zero_first[sym] = fdate
        manifest.append({
            "path": path.relative_to(ROOT).as_posix(), "sha256": digest,
            "bytes": len(raw), "data_rows": row_count,
            "target_symbols": len(target_hit), "trade_date": fdate,
        })
        if len(manifest) % 200 == 0:
            print(f"scanned {len(manifest)} files found={len(found)}/{len(targets)}", flush=True)
        if len(found) == len(targets):
            break
    return found, seen_any, seen_zero_first, manifest, unknown_symbols


def broker_id_ok(s):
    t = str(s).strip()
    if not re.fullmatch(r"\d+(?:\.0+)?", t):
        return False
    try:
        n = float(t)
    except Exception:
        return False
    return n.is_integer() and 1 <= int(n) <= 999


def validate_first_set(rec: dict, calendar_status: str) -> dict:
    rows = rec["contracts"]
    ids = [re.sub(r"\.0+$", "", str(r["contract"])) for r in rows]
    id_dates = [CONTRACT_DATE_RE.match(i) for i in ids]
    prefix_ok = sum(1 for m in id_dates if m and "-".join(m.groups()) == rec["date"])
    uniq = len(set(ids)) == len(ids)
    qty_pos = sum(1 for r in rows if r["qty"] and r["qty"] > 0)
    rate_pos = sum(1 for r in rows if r["rate"] and r["rate"] > 0)
    amt_ok = sum(1 for r in rows if r["amount"] is not None and abs(r["amount"] - r["qty"] * r["rate"]) <= max(1.0, 0.01 * abs(r["amount"] or 1)))
    row_date_ok = sum(1 for r in rows if r["row_date"] == rec["date"])
    broker_ok = sum(1 for r in rows if broker_id_ok(r["buyer"]) and broker_id_ok(r["seller"]))
    rates = [r["rate"] for r in rows if r["rate"]]
    qtys = [r["qty"] for r in rows if r["qty"]]
    return {
        "contracts": len(rows),
        "unique_contract_ids": uniq,
        "contract_id_date_prefix_rows": prefix_ok,
        "qty_positive_rows": qty_pos,
        "rate_positive_rows": rate_pos,
        "amount_arithmetic_rows": amt_ok,
        "row_date_match_rows": row_date_ok,
        "broker_id_rows": broker_ok,
        "nonpositive_rows_same_day": rec.get("nonpositive_rows", 0),
        "seen_rows_same_day": rec.get("seen_rows", 0),
        "price_min": min(rates) if rates else "",
        "price_max": max(rates) if rates else "",
        "volume": sum(qtys) if qtys else "",
        "turnover": round(sum(r["amount"] or 0 for r in rows), 2),
        "session_status": calendar_status,
        "session_verified_open": calendar_status in VERIFIED_OPEN,
        "validation_pass": bool(rows) and uniq and prefix_ok == len(rows) and qty_pos == len(rows) and rate_pos == len(rows) and amt_ok == len(rows) and row_date_ok == len(rows) and broker_ok == len(rows),
    }


def first_pos_from_pairs(pairs):
    pos = [d for d, v in pairs if v is not None and float(v) > 0]
    return min(pos) if pos else ""


def independent_first_dates(targets):
    out = {s: {} for s in targets}
    # chukul historydata JSON
    cdir = ROOT / "data/staging/chukul_historydata"
    if cdir.is_dir():
        for sym in targets:
            p = cdir / f"{sym}.json"
            if not p.exists():
                continue
            try:
                d = json.loads(p.read_text())
                pairs = []
                for ts, v in zip(d.get("t", []), d.get("vol", [])):
                    day = datetime.fromtimestamp(ts, tz=NPT).date().isoformat()
                    pairs.append((day, v))
                fd = first_pos_from_pairs(pairs)
                if fd:
                    out[sym]["chukul"] = fd
            except Exception:
                continue
    # srijan daily
    sdir = ROOT / "data/staging/srijan_nepse_data/daily"
    if sdir.is_dir():
        pairs_by_sym = defaultdict(list)
        for p in sorted(sdir.glob("*/*.csv")):
            try:
                with open(p, newline="", encoding="utf-8-sig") as f:
                    for r in csv.DictReader(f):
                        sym = r.get("symbol")
                        if sym in targets:
                            pairs_by_sym[sym].append((r.get("date", "")[:10], r.get("volume")))
            except Exception:
                continue
        for sym, pairs in pairs_by_sym.items():
            fd = first_pos_from_pairs(pairs)
            if fd:
                out[sym]["srijan"] = fd
    # zeuton
    zp = ROOT / "data/staging/zeuton/nepse_prices.csv"
    if zp.exists():
        best = {}
        with open(zp, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                sym = r.get("symbol")
                if sym not in targets:
                    continue
                d = r.get("date", "")[:10]
                v = r.get("volume")
                if not d or v is None or float(v or 0) <= 0:
                    continue
                if sym not in best or d < best[sym]:
                    best[sym] = d
        for sym, fd in best.items():
            out[sym]["zeuton"] = fd
    # menace unadjusted
    mdir = ROOT / "data/staging/menace"
    if mdir.is_dir():
        for p in sorted(mdir.glob("*_unadjusted.csv")):
            sym = p.name.split("_unadjusted.csv")[0]
            if sym not in targets:
                continue
            pairs = []
            try:
                with open(p, newline="", encoding="utf-8-sig") as f:
                    for r in csv.DictReader(f):
                        pairs.append((r.get("time", "")[:10], r.get("volume")))
            except Exception:
                continue
            fd = first_pos_from_pairs(pairs)
            if fd:
                out[sym]["menace"] = fd
    # sharesansar history JSON
    sdir = ROOT / "data/staging/sharesansar_history"
    if sdir.is_dir():
        for sym in targets:
            p = sdir / f"{sym}.json"
            if not p.exists():
                continue
            try:
                d = json.loads(p.read_text())
                cols = d.get("cols", [])
                vi = cols.index("vol") if "vol" in cols else None
                di = cols.index("d") if "d" in cols else 0
                pos_dates = []
                for row in d.get("rows", []):
                    if vi is not None and row[vi] and float(row[vi]) > 0:
                        pos_dates.append(str(row[di])[:10])
                if pos_dates:
                    out[sym]["sharesansar"] = min(pos_dates)
            except Exception:
                continue
    # sharehub monthly ltp cache
    hdir = ROOT / "data/staging/sharehub_ltp_cache"
    if hdir.is_dir():
        wanted = set(targets)
        candidates = defaultdict(set)
        for mp in sorted(hdir.glob("*.json")):
            try:
                d = json.loads(mp.read_text())
            except Exception:
                continue
            dates = d.get("dates", [])
            series = d.get("series") or {}
            for sym in wanted:
                for entry in series.get(sym, []):
                    try:
                        idx, vol = int(entry[0]), entry[2]
                    except Exception:
                        continue
                    if vol and float(vol) > 0 and 0 <= idx < len(dates):
                        candidates[sym].add(dates[idx])
        for sym, ds in candidates.items():
            out[sym]["sharehub_ltp"] = min(ds)
    return out


def pin_independent_sources(targets):
    rows = []

    def add(path, kind, symbol=""):
        try:
            st = path.stat()
        except OSError:
            return
        rows.append({
            "path": path.relative_to(ROOT).as_posix(),
            "sha256": sha256_file(path), "bytes": st.st_size,
            "source_kind": kind, "symbol": symbol,
        })

    cdir = ROOT / "data/staging/chukul_historydata"
    if cdir.is_dir():
        for sym in targets:
            p = cdir / f"{sym}.json"
            if p.exists():
                add(p, "chukul_historydata", sym)
    sdir = ROOT / "data/staging/srijan_nepse_data/daily"
    if sdir.is_dir():
        for p in sorted(sdir.glob("*/*.csv")):
            add(p, "srijan_daily", "")
    zp = ROOT / "data/staging/zeuton/nepse_prices.csv"
    if zp.exists():
        add(zp, "zeuton_nepse_prices", "")
    mdir = ROOT / "data/staging/menace"
    if mdir.is_dir():
        for p in sorted(mdir.glob("*_unadjusted.csv")):
            sym = p.name.split("_unadjusted.csv")[0]
            if sym in targets:
                add(p, "menace_unadjusted", sym)
    sdir = ROOT / "data/staging/sharesansar_history"
    if sdir.is_dir():
        for sym in targets:
            p = sdir / f"{sym}.json"
            if p.exists():
                add(p, "sharesansar_history", sym)
    hdir = ROOT / "data/staging/sharehub_ltp_cache"
    if hdir.is_dir():
        for p in sorted(hdir.glob("*.json")):
            add(p, "sharehub_ltp_cache", "")
    return rows


def archive_start(files):
    dates = [file_date(p) for p in files]
    return min(d for d in dates if d) if dates else ARCHIVE_START_FALLBACK


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    targets = load_targets()
    calendar = load_calendar()
    found, seen_any, seen_zero_first, manifest, unknown = scan_nepse_data(targets, calendar)
    ind = independent_first_dates(targets)
    ind_manifest = pin_independent_sources(targets)
    files = sorted(p for p in NEPSE_DATA.rglob("*.csv") if p.is_file())
    astart = archive_start(files)

    rows = []
    for sym in sorted(targets):
        meta = targets[sym]
        rec = found.get(sym)
        ind_dates = ind.get(sym, {})
        ind_vals = list(ind_dates.values())
        earliest_ind = min(ind_vals) if ind_vals else ""
        agree = [k for k, v in ind_dates.items() if rec and v == rec["date"]]
        agree_lineages = sorted({SOURCE_LINEAGE.get(k, k) for k in agree})
        coverage_era = ""
        archive_boundary = False
        if rec:
            coverage_era = "FULL_TAPE" if rec["date"] >= FULL_TAPE_START else "PARTIAL_ERA_PRE2021"
            archive_boundary = rec["date"] == astart
        if rec:
            stats = validate_first_set(rec, calendar.get(rec["date"], ""))
            lt = lambda d: bool(d) and d < astart
            boundary = rec["date"] == astart and (lt(earliest_ind) or lt(meta.get("classification_trading_start_date")) or lt(meta.get("lifecycle_valid_from")))
            class_start = meta.get("classification_trading_start_date") or ""
            valid_from = meta.get("lifecycle_valid_from") or ""
            valid_to = meta.get("lifecycle_valid_to") or ""
            identity_ok = (
                (not class_start or rec["date"] >= class_start)
                and (not valid_from or rec["date"] >= valid_from)
                and (not valid_to or rec["date"] <= valid_to)
            )
            if not stats["validation_pass"]:
                tier = "FLOORSHEET_CONTRACT_VALIDATION_FAIL"
            elif boundary:
                tier = "PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE"
            elif not identity_ok:
                tier = "LIFECYCLE_IDENTITY_BOUNDARY_REVIEW"
            elif not stats["session_verified_open"]:
                tier = "NON_VERIFIED_SESSION_REVIEW"
            elif len(agree_lineages) >= 2:
                tier = "MULTI_INDEPENDENT_ARCHIVE_AGREE_FIRST_TRADE_CANDIDATE" if rec["date"] >= FULL_TAPE_START else "MULTI_INDEPENDENT_PRE_FULL_TAPE_ERA_REVIEW"
            elif len(agree_lineages) == 1:
                tier = "SINGLE_INDEPENDENT_AGREE_REVIEW"
            else:
                tier = "FLOORSHEET_ONLY_REVIEW"
            proposed = rec["date"] if tier == "MULTI_INDEPENDENT_ARCHIVE_AGREE_FIRST_TRADE_CANDIDATE" else ""
            rows.append({
                "symbol": sym, "security_id": meta.get("security_id", ""), "isin": meta.get("isin", ""),
                "instrument_type": meta.get("instrument_type", ""),
                "current_first_executed_trade_date": meta.get("first_executed_trade_date", ""),
                "lifecycle_valid_from": meta.get("lifecycle_valid_from", ""),
                "classification_trading_start_date": meta.get("classification_trading_start_date", ""),
                "lifecycle_evidence_status": meta.get("lifecycle_evidence_status", ""),
                "floorsheet_first_positive_date": rec["date"],
                "floorsheet_file": rec["file"], "floorsheet_sha256": rec["sha256"],
                "contracts": stats["contracts"], "volume": stats["volume"], "turnover": stats["turnover"],
                "price_min": stats["price_min"], "price_max": stats["price_max"],
                "contract_validation": "PASS" if stats["validation_pass"] else "FAIL",
                "session_status": stats["session_status"], "session_verified_open": stats["session_verified_open"],
                "independent_first_dates": json.dumps(ind_dates, sort_keys=True),
                "independent_agree_count": len(agree), "independent_agree_sources": "|".join(sorted(agree)),
                "independent_agree_lineage_count": len(agree_lineages), "independent_agree_lineages": "|".join(agree_lineages),
                "coverage_era": coverage_era, "archive_boundary": archive_boundary,
                "earliest_independent_first_date": earliest_ind,
                "seen_any_date": seen_any.get(sym, ""), "first_zero_volume_seen_date": seen_zero_first.get(sym, ""),
                "proposed_first_executed_trade_date": proposed,
                "tier": tier,
                "admitted_records": 0,
            })
        else:
            zdate = seen_zero_first.get(sym, "") or seen_any.get(sym, "")
            tier = "ZERO_VOLUME_ONLY_REVIEW" if zdate else "NO_FLOORSHEET_POSITIVE_VOLUME"
            rows.append({
                "symbol": sym, "security_id": meta.get("security_id", ""), "isin": meta.get("isin", ""),
                "instrument_type": meta.get("instrument_type", ""),
                "current_first_executed_trade_date": meta.get("first_executed_trade_date", ""),
                "lifecycle_valid_from": meta.get("lifecycle_valid_from", ""),
                "classification_trading_start_date": meta.get("classification_trading_start_date", ""),
                "lifecycle_evidence_status": meta.get("lifecycle_evidence_status", ""),
                "floorsheet_first_positive_date": "", "floorsheet_file": "", "floorsheet_sha256": "",
                "contracts": 0, "volume": "", "turnover": "", "price_min": "", "price_max": "",
                "contract_validation": "", "session_status": "", "session_verified_open": "",
                "independent_first_dates": json.dumps(ind_dates, sort_keys=True),
                "independent_agree_count": 0, "independent_agree_sources": "",
                "independent_agree_lineage_count": 0, "independent_agree_lineages": "",
                "coverage_era": "", "archive_boundary": False,
                "earliest_independent_first_date": earliest_ind,
                "seen_any_date": seen_any.get(sym, ""), "first_zero_volume_seen_date": seen_zero_first.get(sym, ""),
                "proposed_first_executed_trade_date": "",
                "tier": tier,
                "admitted_records": 0,
            })

    csv_path = OUT / "symbol_level_first_trade_sweep.csv"
    fields = list(rows[0].keys()) if rows else ["symbol"]
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    mh_path = OUT / "source_hash_manifest.csv"
    with open(mh_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["path", "sha256", "bytes", "data_rows", "target_symbols", "trade_date"])
        w.writeheader()
        w.writerows(manifest)
    ind_path = OUT / "independent_source_hash_manifest.csv"
    with open(ind_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["path", "sha256", "bytes", "source_kind", "symbol"])
        w.writeheader()
        w.writerows(ind_manifest)
    sap = next((r for r in rows if r["symbol"] == "SAPDBL"), {})
    sap_date = sap.get("proposed_first_executed_trade_date") or sap.get("floorsheet_first_positive_date") or ""
    sap_status = sap.get("lifecycle_evidence_status") or targets.get("SAPDBL", {}).get("lifecycle_evidence_status", "")
    summary = {
        "kind": "p131_lifecycle_first_trade_sweep",
        "stamp": "2026-11-30",
        "source": "data/staging/kaggle_floorsheet/NEPSE_data",
        "archive_start": astart,
        "full_tape_start": FULL_TAPE_START,
        "eligible_equities": len(targets),
        "floorsheet_files": len(manifest),
        "floorsheet_positive_symbols": len(found),
        "independent_source_files": len(ind_manifest),
        "source_manifest_scope": "floorsheet_plus_independent_archives",
        "tier_counts": dict(Counter(r["tier"] for r in rows)),
        "contract_validation_pass": sum(1 for r in rows if r.get("contract_validation") == "PASS"),
        "proposed_first_trade_count": sum(1 for r in rows if r.get("proposed_first_executed_trade_date")),
        "admitted_records": 0,
        "sapdbl_reconciliation": {
            "symbol": "SAPDBL",
            "first_executed_trade_date": sap_date,
            "proposed_first_executed_trade_date": sap.get("proposed_first_executed_trade_date", ""),
            "tier": sap.get("tier", ""),
            "lifecycle_evidence_status": sap_status,
            "action": "RECONCILED_IN_SWEEP_OUTPUT_ONLY" if sap_date else "NO_FLOORSHEET_POSITIVE_VOLUME",
            "canonical_security_master_changed": False,
        },
        "unknown_noneligible_symbols_seen": len(unknown),
        "method_note": "Contract tape is exchange-origin content via Kaggle mirror, not authenticated primary capture. Proposal requires contract PASS incl. numeric integer broker IDs on every row, verified-open session, lifecycle_valid_from/valid_to boundary (present-day active flags are not historical gates), full-tape coverage era, not archive boundary, and >=2 independent publisher lineages agreeing; no admission.",
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (OUT / "sapdbl_reconciliation.csv").write_text(
        "symbol,first_executed_trade_date,proposed_first_executed_trade_date,tier,lifecycle_evidence_status,action,canonical_security_master_changed,admitted_records\n"
        f"SAPDBL,{sap_date},{sap.get('proposed_first_executed_trade_date', '')},{sap.get('tier', '')},{sap_status},{'RECONCILED_IN_SWEEP_OUTPUT_ONLY' if sap_date else 'NO_FLOORSHEET_POSITIVE_VOLUME'},false,0\n")
    (OUT / "methodology.md").write_text(f"""# P131 lifecycle first-trade sweep methodology

Source contract tape: `data/staging/kaggle_floorsheet/NEPSE_data` ({len(manifest)} files, archive_start={astart}).
Eligible universe: `security_master/security_master.csv` equities ({len(targets)}).

For each symbol the earliest file containing at least one positive-volume contract (quantity>0 and rate>0) is selected. The full same-day positive contract set is validated for unique contract IDs (normalized for float formatting), YYYYMMDD contract-ID date prefix, row date == file date, positive quantity/rate, amount ~= quantity*rate, and buyer/seller broker IDs that normalize to positive integer broker codes on every contract. Session status is joined from `calendar/trading_calendar.csv`; only `verified_open`/`verified_exceptional_open` sessions are treated as verified open.

First positive-volume dates are compared with independent staged archives: chukul historydata, srijan daily OHLCV, zeuton, menace unadjusted, ShareSansar history, and ShareHub monthly LTP cache. Each independent earliest positive-volume date is computed as the minimum date across all rows, independent of source row ordering. Agreement is counted by upstream publisher lineage (`SOURCE_LINEAGE`), not repository count: zeuton is treated as ShareSansar-lineage, so it cannot corroborate ShareSansar by itself. Floorsheet files are hashed in `source_hash_manifest.csv`; every independent archive input read is hashed in `independent_source_hash_manifest.csv`.

A first-execution proposal requires contract validation PASS, verified-open session, lifecycle boundary checks (`classification_trading_start_date`/`lifecycle_valid_from` lower bounds and `lifecycle_valid_to` upper bound when present; present-day `active_status`/`permitted_to_trade` flags are not used as historical gates), not merely the archive-start boundary, full-tape coverage era (`>= {FULL_TAPE_START}`; earlier dates are `MULTI_INDEPENDENT_PRE_FULL_TAPE_ERA_REVIEW` because pre-2021 kaggle tape is partial), and >=2 independent publisher lineages agreeing with the floorsheet first positive date. Single-lineage, floorsheet-only, boundary, and pre-full-tape results remain review tiers.

SAPDBL is reconciled in sweep output only through the same gates: no symbol-specific override is applied; canonical security master is unchanged and admitted_records=0.
""")
    print(json.dumps({"tiers": summary["tier_counts"], "files": len(manifest), "positive_symbols": len(found)}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
