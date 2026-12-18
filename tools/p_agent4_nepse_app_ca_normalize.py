#!/usr/bin/env python3
"""Normalize acquired NEPSE application dividend/AGM JSON payloads into
structured CA records. Read-only over evidence/captures/p_agent4_nepse_app_ca_2026-12-02/.

Emits evidence/p_agent4_nepse_app_ca_records_2026-12-02.jsonl — one line
per application record carrying dividendsNotice {cashDividend, bonusShare,
rightShare, financialYear}, bookCloseNotice, agmNotice and document refs.
DECLARED_UNATTESTED — admitted_records=0.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAPDIR = ROOT / "evidence" / "captures" / "p_agent4_nepse_app_ca_2026-12-02"
OUT = ROOT / "evidence" / "p_agent4_nepse_app_ca_records_2026-12-02.jsonl"
STAMP = "2026-12-02"


def rows_of(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for k in ("content", "data", "results"):
            if isinstance(payload.get(k), list):
                return payload[k]
    return []


def slim_notice(n):
    if not isinstance(n, dict):
        return None
    fy = n.get("financialYear") or {}
    out = {"fyName": fy.get("fyName"), "fyNameNepali": fy.get("fyNameNepali")}
    for k, v in n.items():
        if k == "financialYear":
            continue
        if isinstance(v, (int, float, str)) or v is None:
            out[k] = v
        elif isinstance(v, dict):
            out[k] = {kk: vv for kk, vv in v.items()
                      if isinstance(vv, (int, float, str)) or vv is None}
    return out


def main():
    n_files = n_records = n_ca = 0
    with open(OUT, "w") as out:
        for f in sorted(CAPDIR.glob("*_*.json")):
            if f.name == "fetch_ledger.jsonl":
                continue
            try:
                payload = json.loads(f.read_text())
            except ValueError:
                continue
            n_files += 1
            sym_kind = f.name.rsplit("_", 2)[0]
            for r in rows_of(payload):
                if not isinstance(r, dict):
                    continue
                cn = r.get("companyNews") or {}
                n_records += 1
                div = slim_notice(cn.get("dividendsNotice"))
                bc = slim_notice(cn.get("bookCloseNotice"))
                agm = slim_notice(cn.get("agmNotice"))
                has_ca = any((d or {}).get(k) not in (None, 0, 0.0, "")
                             for d in (div,) if d
                             for k in ("cashDividend", "bonusShare",
                                       "rightShare"))
                if has_ca:
                    n_ca += 1
                out.write(json.dumps({
                    "source_file": f.name,
                    "source_sha256": __import__("hashlib").sha256(
                        f.read_bytes()).hexdigest(),
                    "symbol": (cn.get("security") or {}).get("symbol",
                                                          sym_kind),
                    "kind": f.name.split("_")[-2]
                    if "_" in f.name else "",
                    "application_id": r.get("id"),
                    "news_type": cn.get("newsType"),
                    "news_headline": cn.get("newsHeadline"),
                    "news_body": cn.get("newsBody"),
                    "added_date": cn.get("addedDate"),
                    "expiry_date": cn.get("expiryDate"),
                    "security": {
                        "isin": (cn.get("security") or {}).get("isin"),
                        "face_value": (cn.get("security") or {})
                        .get("faceValue"),
                        "listing_date": (cn.get("security") or {})
                        .get("listingDate"),
                    },
                    "dividends_notice": div,
                    "book_close_notice": bc,
                    "agm_notice": agm,
                    "documents": [
                        {"filePath": d.get("filePath"),
                         "encryptedId": d.get("encryptedId"),
                         "submittedDate": d.get("submittedDate")}
                        for d in (r.get("applicationDocumentDetailsList")
                                  or []) if isinstance(d, dict)],
                    "verification_status": "DECLARED_UNATTESTED",
                    "admitted_records": 0,
                }) + "\n")
    print(json.dumps({"files": n_files, "records": n_records,
                      "records_with_ca_fields": n_ca}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
