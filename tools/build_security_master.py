"""Build the consolidated security identity/lifecycle master and the
derived admission-evidence feeds consumed by master_admission.

Reads the pinned PR #469 baseline through lifecycle_baseline (fail-closed)
plus the local OHLCV exception ledger, and emits:

- evidence/security_identity_lifecycle_master_<date>.csv  (P3 master)
- evidence/admission_evidence_<kind>_<date>.csv            (4 feeds)
- evidence/admission_evidence_manifest_<date>.json         (source pins)

Everything emitted is derived research data. Nothing is admitted, no raw
source is mutated, and unverified lifecycle rows are simply absent from the
lifecycle feed so they classify as Tier C rather than malformed evidence.
The repeats feed is populated only when --repeat-candidates points at the
SHA-verified repeated-adjacent-OHLCV artifact CSV (scanner actions artifact
14985599288); both endpoints of every repeated pair are quarantined
conservatively because the artifact cannot say which row is genuine.
"""
import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import lifecycle_baseline
from master_admission import read_csv

LEDGER = "evidence/ohlcv_exception_recovery_ledger_2026-11-28.csv"
AS_OF = "2026-11-29T00:00:00+00:00"
CAPTURED = "2026-11-28T00:00:00+00:00"
AVAILABLE = "2026-11-28T01:00:00+00:00"
SESSION_STATUS = {
    "verified_open": "VERIFIED_OPEN",
    "verified_exceptional_open": "VERIFIED_EXCEPTIONAL_OPEN",
    "verified_closed": "VERIFIED_CLOSED",
    "verified_exceptional_closed": "VERIFIED_EXCEPTIONAL_CLOSED",
    "project_accepted_open": "PROJECT_ACCEPTED_OPEN",
}
EVIDENCE_KINDS = ("lifecycle", "sessions", "exceptions", "repeats")

# Provenance for the repeated-adjacent-OHLCV candidate artifact. The ZIP
# SHA-256 is pinned in artifact_preflight.py (REPEAT_SHA); the CSV itself is
# supplied via --repeat-candidates.
REPEAT_ARTIFACT = {
    "repository": "jaljala044/nepse-elite-ai-scanner-pro",
    "commit": "136d376cafed8ca36a1fbf061befe2383a775f0b",
    "artifact_id": "14985599288",
    "name": "repeated_adjacent_ohlcv_candidates.csv",
    "zip_sha256": "4b8b7c27c642fee768eb3b031928e785a5ef296dc346b4d5c3b8212ba09def67",
}
REPEAT_AVAILABLE = "2026-11-25T02:30:00+00:00"
CONFLICT_AVAILABLE = "2026-11-29T02:00:00+00:00"


def write_csv(path, fields, rows):
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=fields)
    w.writeheader()
    w.writerows(rows)
    path.write_text(out.getvalue())
    return path.read_bytes()


CHUKUL_DIR = (Path(__file__).resolve().parent.parent.parent
              / "nepse-elite-ai-scanner-pro" / "data" / "evidence" / "raw"
              / "chukul" / "historydata" / "2026-11-29" / "symbols")
NPT = timezone(timedelta(hours=5, minutes=45))


def chukul_rows(symbol, payload_path):
    """Yield (trade_date, open, high, low, close, volume) from a Chukul payload.

    Payloads are parallel arrays keyed t/o/h/l/c/vol/amt with unix
    timestamps; dates are normalized to Asia/Kathmandu (NPT).
    """
    doc = json.loads(payload_path.read_text())
    cols = doc
    for i, ts in enumerate(cols["t"]):
        day = datetime.fromtimestamp(float(ts), tz=NPT).date().isoformat()
        yield day, cols["o"][i], cols["h"][i], cols["l"][i], cols["c"][i], cols["vol"][i]


def build(root, stamp, out_dir="evidence", include_chukul=False, repeat_candidates=None, conflict_keys=None, require_open_session=False):
    root = Path(root)
    out = root / out_dir
    out.mkdir(parents=True, exist_ok=True)
    manifest = lifecycle_baseline.load_manifest(root / "evidence/pr469_baseline_manifest.json")
    raw = lifecycle_baseline.load_raw(root, manifest)
    lifecycle = read_csv(raw["lifecycle"])
    sessions = read_csv(raw["sessions"])
    events = read_csv(raw["events"])
    classification = {str(r["id"]): r for r in json.loads(raw["classification_parsed"])}

    life_by_symbol = {r["symbol"]: r for r in lifecycle}
    first_trade = {r["symbol"]: r["event_date"] for r in events if r["event_type"] == "first_executed_trade"}
    event_counts = Counter(r["symbol"] for r in events)

    master_fields = [
        "security_id", "symbol", "isin", "instrument_type", "permitted_to_trade",
        "active_status", "classification_trading_start_date", "lifecycle_valid_from",
        "lifecycle_valid_to", "lifecycle_evidence_status", "lifecycle_evidence_uri",
        "first_executed_trade_date", "lifecycle_event_count",
    ]
    master_rows = []
    for r in sorted(lifecycle, key=lambda x: x["symbol"]):
        cls = classification.get(r["security_id"], {})
        master_rows.append({
            "security_id": r["security_id"], "symbol": r["symbol"],
            "isin": cls.get("isin", ""), "instrument_type": r["instrument_type"],
            "permitted_to_trade": cls.get("permittedToTrade", ""),
            "active_status": (cls.get("instrumentType") or {}).get("activeStatus", ""),
            "classification_trading_start_date": str(cls.get("tradingStartDate") or "")[:10],
            "lifecycle_valid_from": r["valid_from"], "lifecycle_valid_to": r["valid_to"],
            "lifecycle_evidence_status": r["valid_from_evidence_status"],
            "lifecycle_evidence_uri": r["valid_from_evidence_uri"],
            "first_executed_trade_date": first_trade.get(r["symbol"], ""),
            "lifecycle_event_count": event_counts.get(r["symbol"], 0),
        })
    master_path = out / f"security_identity_lifecycle_master_{stamp}.csv"
    master_bytes = write_csv(master_path, master_fields, master_rows)

    integrated = manifest.get("integrated_at_utc", AS_OF)
    life_rows = [{
        "security_id": r["security_id"], "symbol": r["symbol"],
        "instrument_type": "Equity", "status": "TRADING", "review_status": "VERIFIED",
        "effective_from": r["valid_from"], "effective_to": r["valid_to"],
        "available_at": integrated, "evidence_ref": r["valid_from_evidence_uri"],
    } for r in lifecycle if r["valid_from"]]
    sess_rows = [{
        "trade_date": r["date"], "status": SESSION_STATUS[r["status"]],
        "available_at": r.get("verified_at_utc") or r.get("retrieved_at_utc") or integrated,
        "evidence_ref": r.get("evidence_uri", ""),
    } for r in sessions]

    open_days = {r["trade_date"] for r in sess_rows
                 if r["status"] in ("VERIFIED_OPEN",
                                    "VERIFIED_EXCEPTIONAL_OPEN")}
    non_session_dropped = {"sharesansar_history": 0, "chukul_history": 0}

    ledger = list(csv.DictReader((root / LEDGER).open(newline="", encoding="utf-8-sig")))
    exc_rows = []
    sid_by_symbol = {r["symbol"]: r["security_id"] for r in lifecycle}
    for r in ledger:
        exc_rows.append({
            "symbol": r["symbol"], "trade_date": r["date"], "security_id": sid_by_symbol.get(r["symbol"], ""),
            "available_at": AVAILABLE, "evidence_ref": LEDGER,
        })

    rep_rows = []
    rep_path = Path(repeat_candidates) if repeat_candidates else None
    if rep_path is not None and rep_path.is_file():
        rep_ref = (f"github-actions-artifact:{REPEAT_ARTIFACT['repository']}"
                   f"#{REPEAT_ARTIFACT['artifact_id']}:{REPEAT_ARTIFACT['name']}")
        endpoints = set()
        for r in read_csv(rep_path.read_bytes()):
            symbol = r["symbol"].strip()
            for d in (r["previous_date"].strip(), r["current_date"].strip()):
                endpoints.add((symbol, d))
        for symbol, d in sorted(endpoints):
            rep_rows.append({
                "symbol": symbol, "trade_date": d,
                "security_id": sid_by_symbol.get(symbol, ""),
                "available_at": REPEAT_AVAILABLE, "evidence_ref": rep_ref,
            })

    # Cross-source disagreements (Chukul vs ShareSansar exact-OHLC
    # mismatches) quarantine the represented candidate row: two archives
    # disagreeing means the surviving row cannot be trusted at face value.
    conf_rows = []
    conf_path = Path(conflict_keys) if conflict_keys else None
    if conf_path is not None and conf_path.is_file():
        rel_conf = conf_path.resolve().relative_to(root.resolve()).as_posix() \
            if conf_path.resolve().is_relative_to(root.resolve()) else str(conf_path)
        for r in read_csv(conf_path.read_bytes()):
            conf_rows.append({
                "symbol": r["symbol"].strip(), "trade_date": r["trade_date"].strip(),
                "security_id": sid_by_symbol.get(r["symbol"].strip(), ""),
                "available_at": CONFLICT_AVAILABLE, "evidence_ref": rel_conf,
            })

    feeds = {
        "lifecycle": (["security_id","symbol","instrument_type","status","review_status","effective_from","effective_to","available_at","evidence_ref"], life_rows),
        "sessions": (["trade_date","status","available_at","evidence_ref"], sess_rows),
        "exceptions": (["symbol","trade_date","security_id","available_at","evidence_ref"], exc_rows + conf_rows),
        "repeats": (["symbol","trade_date","security_id","available_at","evidence_ref"], rep_rows),
    }
    evidence_manifest = {}
    for kind, (fields, rows) in feeds.items():
        path = out / f"admission_evidence_{kind}_{stamp}.csv"
        data = write_csv(path, fields, rows)
        entry = {
            "local_path": path.relative_to(root).as_posix(),
            "sha256": hashlib.sha256(data).hexdigest(),
            "commit": manifest["upstream"]["head_commit"],
            "repository": manifest["upstream"]["repository"],
            "source_path": f"derived:{path.name}",
        }
        if kind == "repeats" and rows:
            entry.update({
                "commit": REPEAT_ARTIFACT["commit"],
                "repository": REPEAT_ARTIFACT["repository"],
                "source_path": (f"actions-artifact:{REPEAT_ARTIFACT['artifact_id']}"
                                f":{REPEAT_ARTIFACT['name']}@sha256:{REPEAT_ARTIFACT['zip_sha256']}"),
            })
        evidence_manifest[kind] = entry

    SS_DIR = root / "data/staging/sharesansar_history"
    SS_CAPTURED = "2026-11-29T00:00:00+00:00"
    SS_AVAILABLE = "2026-11-29T01:00:00+00:00"
    source_fields = ["symbol", "trade_date", "price_basis", "open", "high", "low", "close", "volume", "provenance_ref"]
    exc_source_rows = []
    ss_source_rows = []
    ss_dates = set()
    cand_rows = []
    for i, r in enumerate(ledger, start=1):
        prov = f"{r['source_blob_sha256']}:{r['source_line']}"
        cand_rows.append({
            "candidate_set": "exception_ledger", "security_id": sid_by_symbol.get(r["symbol"], ""),
            "symbol": r["symbol"], "trade_date": r["date"], "price_basis": "raw",
            "open": r["open"], "high": r["high"], "low": r["low"], "close": r["close"],
            "volume": "", "source_id": "exception_ledger_2026-11-28", "source_record": str(i),
            "captured_at": CAPTURED, "available_at": AVAILABLE,
            "provenance_ref": prov,
        })
        exc_source_rows.append({
            "symbol": r["symbol"], "trade_date": r["date"], "price_basis": "raw",
            "open": r["open"], "high": r["high"], "low": r["low"], "close": r["close"],
            "volume": "", "provenance_ref": prov,
        })
    for path in sorted(SS_DIR.glob("*.json")):
        symbol = path.stem
        blob = hashlib.sha256(path.read_bytes()).hexdigest()
        doc = json.loads(path.read_text())
        cols = doc["cols"]
        idx = {c: n for n, c in enumerate(cols)}
        prov = f"{blob}:{symbol}.json"
        for row in doc["rows"]:
            if require_open_session and row[idx["d"]] not in open_days:
                non_session_dropped["sharesansar_history"] += 1
                continue
            n = len(ss_source_rows) + 1
            vals = {
                "symbol": symbol, "trade_date": row[idx["d"]], "price_basis": "raw",
                "open": row[idx["o"]], "high": row[idx["h"]], "low": row[idx["l"]],
                "close": row[idx["c"]], "volume": row[idx["vol"]],
            }
            ss_source_rows.append({**vals, "provenance_ref": prov})
            ss_dates.add((symbol, vals["trade_date"]))
            cand_rows.append({
                "candidate_set": "sharesansar_history", "security_id": sid_by_symbol.get(symbol, ""),
                **vals, "source_id": "sharesansar_history_2026-11-29", "source_record": str(n),
                "captured_at": SS_CAPTURED, "available_at": SS_AVAILABLE,
                "provenance_ref": prov,
            })

    ch_source_rows = []
    chukul_skipped = 0
    if include_chukul:
        CH_CAPTURED = "2026-11-29T00:00:00+00:00"
        CH_AVAILABLE = "2026-11-29T01:00:00+00:00"
        for path in sorted(CHUKUL_DIR.glob("*.json")):
            symbol = path.stem
            if symbol not in sid_by_symbol:
                continue
            blob = hashlib.sha256(path.read_bytes()).hexdigest()
            prov = f"{blob}:{symbol}.json"
            try:
                bars = list(chukul_rows(symbol, path))
            except (ValueError, KeyError, TypeError, IndexError, OSError):
                chukul_skipped += 1
                continue
            for day, o, h, l, c, v in bars:
                if (symbol, day) in ss_dates:
                    continue
                if require_open_session and day not in open_days:
                    non_session_dropped["chukul_history"] += 1
                    continue
                n = len(ch_source_rows) + 1
                try:
                    vol = int(float(v))
                except (TypeError, ValueError):
                    vol = ""
                vals = {
                    "symbol": symbol, "trade_date": day, "price_basis": "raw",
                    "open": o, "high": h, "low": l, "close": c, "volume": vol,
                }
                ch_source_rows.append({**vals, "provenance_ref": prov})
                cand_rows.append({
                    "candidate_set": "chukul_history", "security_id": sid_by_symbol[symbol],
                    **vals, "source_id": "chukul_historydata_2026-11-29", "source_record": str(n),
                    "captured_at": CH_CAPTURED, "available_at": CH_AVAILABLE,
                    "provenance_ref": prov,
                })

    # Candidates are written per candidate_set so no single artifact
    # exceeds the git host's 100 MB file limit; consumers glob
    # admission_candidates_*_<stamp>.csv.
    cand_fields = ["candidate_set","security_id","symbol","trade_date","price_basis","open","high","low","close","volume","source_id","source_record","captured_at","available_at","provenance_ref"]
    cand_paths = []
    for cand_set in ("exception_ledger", "sharesansar_history", "chukul_history"):
        subset = [r for r in cand_rows if r["candidate_set"] == cand_set]
        if not subset:
            continue
        cand_path = out / f"admission_candidates_{cand_set}_{stamp}.csv"
        write_csv(cand_path, cand_fields, subset)
        cand_paths.append(cand_path.relative_to(root).as_posix())

    exc_src_path = out / f"admission_source_exception_ledger_{stamp}.csv"
    exc_src_bytes = write_csv(exc_src_path, source_fields, exc_source_rows)
    ss_src_path = out / f"admission_source_sharesansar_{stamp}.csv"
    ss_src_bytes = write_csv(ss_src_path, source_fields, ss_source_rows)
    ch_src_path = out / f"admission_source_chukul_{stamp}.csv"
    ch_src_bytes = write_csv(ch_src_path, source_fields, ch_source_rows) if include_chukul else b""

    sources_manifest = {
        "exception_ledger_2026-11-28": {
            "local_path": exc_src_path.relative_to(root).as_posix(),
            "sha256": hashlib.sha256(exc_src_bytes).hexdigest(),
            "commit": manifest["upstream"]["head_commit"],
            "repository": manifest["upstream"]["repository"],
            "source_path": f"derived:{LEDGER}",
        },
        "sharesansar_history_2026-11-29": {
            "local_path": ss_src_path.relative_to(root).as_posix(),
            "sha256": hashlib.sha256(ss_src_bytes).hexdigest(),
            "commit": "e627168ffb4a9dfd1a56651030140d94baf75422",
            "repository": "OmitNomis/ShareSansarScraper",
            "source_path": "derived:data/staging/sharesansar_history/*.json",
        },
    }
    if include_chukul:
        sources_manifest["chukul_historydata_2026-11-29"] = {
            "local_path": ch_src_path.relative_to(root).as_posix(),
            "sha256": hashlib.sha256(ch_src_bytes).hexdigest(),
            "commit": manifest["upstream"]["head_commit"],
            "repository": manifest["upstream"]["repository"],
            "source_path": "derived:data/evidence/raw/chukul/historydata/2026-11-29/symbols/*.json",
        }
    src_manifest_path = out / f"exception_admission_sources_{stamp}.json"
    src_manifest_path.write_text(json.dumps(sources_manifest, indent=2) + "\n")
    ev_manifest_path = out / f"admission_evidence_manifest_{stamp}.json"
    ev_manifest_path.write_text(json.dumps(evidence_manifest, indent=2) + "\n")

    return {
        "master": str(master_path.relative_to(root)), "master_rows": len(master_rows),
        "master_sha256": hashlib.sha256(master_bytes).hexdigest(),
        "evidence_manifest": str(ev_manifest_path.relative_to(root)),
        "feeds": {k: len(v[1]) for k, v in feeds.items()},
        "candidates": cand_paths, "candidate_rows": len(cand_rows),
        "source_extracts": {"exception_ledger": len(exc_source_rows), "sharesansar_history": len(ss_source_rows), "chukul_history": len(ch_source_rows)},
        "chukul_payloads_skipped": chukul_skipped,
        "sources_manifest": str(src_manifest_path.relative_to(root)),
        "unjoined_repeats_inventory": not rep_rows,
        "require_open_session": require_open_session,
        "non_session_rows_dropped": non_session_dropped if require_open_session else None,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    p.add_argument("--out-dir", default="evidence")
    p.add_argument("--include-chukul", action="store_true")
    p.add_argument("--repeat-candidates", type=Path,
                   default=Path("data/artifacts/repeat_14985599288/repeated_adjacent_ohlcv_candidates.csv"),
                   help="extracted repeated_adjacent_ohlcv_candidates.csv from the pinned scanner artifact")
    p.add_argument("--conflict-keys", type=Path,
                   default=Path("evidence/cross_source_agreement_2026-11-29.csv"),
                   help="cross-source OHLC mismatch CSV from tools/cross_source_agreement.py; joined into the exceptions quarantine feed")
    p.add_argument("--require-open-session", action="store_true",
                   help="drop ShareSansar/Chukul candidate rows whose trade_date is not a VERIFIED_OPEN/VERIFIED_EXCEPTIONAL_OPEN session (V5 phantom-bar ingest filter)")
    a = p.parse_args()
    print(json.dumps(build(a.root, a.stamp, a.out_dir, a.include_chukul, a.repeat_candidates, a.conflict_keys, a.require_open_session), indent=2))


if __name__ == "__main__":
    main()
