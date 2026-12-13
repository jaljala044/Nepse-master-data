#!/usr/bin/env python3
"""Build deterministic Agent 2 HOLD-only exception registers from pinned CI artifacts.

Inputs are the immutable GitHub Actions artifacts identified below. The script
validates ZIP and member hashes before selecting observations. It never promotes
records, edits source data, or changes production/AI controls.
"""
from __future__ import annotations
import csv, hashlib, io, json, os, urllib.parse, urllib.request, zipfile
from collections import Counter, defaultdict
from pathlib import Path

REPO = "jaljala044/Nepse-master-data"
ORIGINAL_ARTIFACT_ID = 16026473973
EXTENSION_ARTIFACT_ID = 16027706120
ORIGINAL_ZIP_SHA256 = "2dace52126729886ef6640d833c71a2c6c41ae1fc4a80bd546f664c4cd257a9f"
EXTENSION_ZIP_SHA256 = "c1a79e565edbd5bc2685b32825f38ea39220a940c786c3bce82a3dec0a3fa343"
HEAD = "e83899aff014bbc4c4f3cd27e29367eafba54371"
OUT = Path("evidence/agent2_recovery")

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def download_artifact(artifact_id: int, expected_sha: str) -> bytes:
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("GH_TOKEN/GITHUB_TOKEN is required")
    url = f"https://api.github.com/repos/{REPO}/actions/artifacts/{artifact_id}/zip"
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "agent2-exception-register-builder",
    })
    class StripAuthorizationOnExternalRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, original, fp, code, msg, headers, newurl):
            redirected = super().redirect_request(original, fp, code, msg, headers, newurl)
            if redirected and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(original.full_url).netloc:
                for key in list(redirected.headers):
                    if key.lower() in ("authorization", "x-github-api-version"):
                        del redirected.headers[key]
            return redirected
    opener = urllib.request.build_opener(StripAuthorizationOnExternalRedirect())
    with opener.open(req, timeout=90) as response:
        data = response.read()
    actual = sha(data)
    if actual != expected_sha:
        raise AssertionError(f"artifact {artifact_id} SHA256 mismatch: {actual}")
    return data

def verify_members(zf: zipfile.ZipFile, prefix: str = "") -> None:
    sums = zf.read(prefix + "SHA256SUMS.txt").decode("utf-8")
    for line in sums.splitlines():
        if not line.strip():
            continue
        digest, name = line.split("  ", 1)
        actual = sha(zf.read(prefix + name))
        if actual != digest:
            raise AssertionError(f"member hash mismatch: {prefix + name}: {actual}")

def read_csv_bytes(data: bytes) -> tuple[list[str], list[dict[str, str]]]:
    text = data.decode("utf-8")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    rows = list(reader)
    if not reader.fieldnames:
        raise AssertionError("CSV header missing")
    return list(reader.fieldnames), rows

def write_csv(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

def load_or_download_artifact(artifact_id: int, expected_sha: str, path: Path) -> bytes:
    if path.exists():
        data = path.read_bytes()
        if sha(data) != expected_sha:
            raise AssertionError(f"preserved artifact hash mismatch: {path}")
        return data
    data = download_artifact(artifact_id, expected_sha)
    path.write_bytes(data)
    return data

OWNER_CLOSURE_COMMIT = "9cdbb545297eeb0ae05d279babad72b164b0a84b"
OWNER_CLOSURE_PR = 116
OWNER_CLOSURE_BLOB_SHA1 = "7f06ea2d466a0fcb60d27835f7517a0baf265a5b"
OWNER_CLOSURE_NAME = "owner_collection_closure_2026-12-13.json"


def validate_owner_closure(raw: bytes) -> dict:
    """Validate exact owner-approved overlay without certifying/admitting it."""
    git_blob = hashlib.sha1(
        b"blob " + str(len(raw)).encode("ascii") + bytes([0]) + raw
    ).hexdigest()
    if git_blob != OWNER_CLOSURE_BLOB_SHA1:
        raise AssertionError("owner closure source blob does not match pinned PR #116 commit")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AssertionError("owner closure JSON is malformed") from exc
    if (payload.get("schema") != "nepse-owner-collection-closure/v1"
            or payload.get("date") != "2026-12-13"
            or payload.get("owner_review") != "CLOSED"
            or payload.get("collection") != "CLOSED"
            or payload.get("recollect") is not False):
        raise AssertionError("owner closure control metadata mismatch")
    records = payload.get("records")
    if not isinstance(records, list) or len(records) != 2:
        raise AssertionError("owner closure must contain exactly two approved identities")
    by_key = {(r.get("symbol"), str(r.get("security_id")), r.get("trade_date")): r
              for r in records if isinstance(r, dict)}
    if len(by_key) != 2:
        raise AssertionError("owner closure identities are duplicate or malformed")
    mpfl = by_key.get(("MPFL", "471", "2017-08-06"))
    cycl = by_key.get(("CYCL", "8065", "2022-06-22"))
    if mpfl is None or cycl is None:
        raise AssertionError("owner closure exact security identities mismatch")
    for record in (mpfl, cycl):
        if (record.get("collection_status") != "CLOSED_OWNER_ACCEPTED"
                or record.get("independently_certified") is not False
                or record.get("admitted") is not False):
            raise AssertionError("owner closure technical/admission restriction changed")
        chart_key = ("owner_approved_chart_ohlc" if record["symbol"] == "MPFL"
                     else "owner_approved_chart_ohlcv")
        chart = record.get(chart_key)
        if not isinstance(chart, dict) or chart.get("approval_status") != "OWNER_ACCEPTED":
            raise AssertionError("owner-approved chart evidence missing")
    if (mpfl.get("owner_accepted_turnover_npr") != "6050"
            or mpfl["owner_approved_chart_ohlc"].get("provider") != "ShareHub"
            or mpfl["owner_approved_chart_ohlc"].get("adjustment_factor_verified") is not False):
        raise AssertionError("MPFL owner-approved values or uncertainty changed")
    if (cycl.get("owner_accepted_turnover_npr") is not None
            or cycl.get("owner_accepted_observed_turnover_npr") != "5436.10"
            or cycl.get("observed_turnover_scope") != "ALL_RECOVERED_TRANSACTIONS_SEGMENT_UNVERIFIED"
            or cycl.get("technical_status") != "NO_TRADE_CONFLICT_PRESERVED"
            or cycl["owner_approved_chart_ohlcv"].get("provider") != "NepseAlpha"):
        raise AssertionError("CYCL observed turnover/no-trade distinction changed")
    return payload


def load_owner_closure() -> tuple[dict, bytes]:
    raw = (OUT / OWNER_CLOSURE_NAME).read_bytes()
    return validate_owner_closure(raw), raw


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    owner_closure, owner_closure_raw = load_owner_closure()
    original_path = OUT / f"original_recovery_artifact_{ORIGINAL_ARTIFACT_ID}.zip"
    extension_path = OUT / f"calendar_extension_artifact_{EXTENSION_ARTIFACT_ID}.zip"
    original_zip = load_or_download_artifact(ORIGINAL_ARTIFACT_ID, ORIGINAL_ZIP_SHA256, original_path)
    extension_zip = load_or_download_artifact(EXTENSION_ARTIFACT_ID, EXTENSION_ZIP_SHA256, extension_path)

    with zipfile.ZipFile(io.BytesIO(original_zip)) as zf:
        verify_members(zf)
        recovery_manifest = json.loads(zf.read("recovery_manifest.json"))
        identity_fields, research_rows = read_csv_bytes(zf.read("research_recovery_hold.csv"))
    identity_rows = [r for r in research_rows if r["identity_review"] == "UNRESOLVED_OR_CONFLICT"]
    if len(identity_rows) != 3623:
        raise AssertionError(f"identity exceptions: expected 3623, got {len(identity_rows)}")
    if any(r["action"] != "HOLD" or r["eligible"].lower() != "false" or
           r["publication_authentication"] != "UNVERIFIED" for r in identity_rows):
        raise AssertionError("identity exception control state changed")
    write_csv(OUT / "identity_exception_register.csv", identity_fields, identity_rows)

    with zipfile.ZipFile(io.BytesIO(extension_zip)) as zf:
        verify_members(zf, "extension-run-a/")
        extension_manifest = json.loads(zf.read("extension-run-a/extension_manifest.json"))
        calendar_fields, calendar_rows = read_csv_bytes(
            zf.read("extension-run-a/calendar_validation_register.csv"))
    review_rows = []
    for source in calendar_rows:
        r = dict(source)
        if r["agreement"] == "UNKNOWN":
            r["review_class"] = "MISSING_CALENDAR_EVIDENCE"
            r["review_reason"] = (
                "calendar evidence missing; baseline evidence missing"
                if not r["calendar_status"] and not r["baseline_status"]
                else "calendar evidence missing; baseline evidence present"
            )
        elif r["calendar_status"] == "verified_exceptional_open":
            r["review_class"] = "EXCEPTIONAL_OPEN_REVIEW"
            r["review_reason"] = "exceptional-open observation requires calendar-owner confirmation"
        else:
            continue
        r.update(action="HOLD", eligible="false", publication_authentication="UNVERIFIED")
        review_rows.append(r)
    review_fields = calendar_fields + [
        "review_class", "review_reason", "action", "eligible", "publication_authentication"
    ]
    counts = Counter(r["review_class"] for r in review_rows)
    if len(review_rows) != 320 or counts != {
        "MISSING_CALENDAR_EVIDENCE": 258, "EXCEPTIONAL_OPEN_REVIEW": 62
    }:
        raise AssertionError(f"calendar review population mismatch: {len(review_rows)} {counts}")
    unresolved_dates = sorted({
        r["trading_date"] for r in review_rows
        if r["review_class"] == "MISSING_CALENDAR_EVIDENCE"
    })
    if len(unresolved_dates) != 6:
        raise AssertionError(f"expected six unresolved calendar dates, got {unresolved_dates}")
    write_csv(OUT / "calendar_review_exception_register.csv", review_fields, review_rows)

    investigations = [
        {
            "trading_date": "2015-02-19",
            "investigation_outcome": "CLOSED_CONFIRMED_BY_EXCHANGE_SPECIFIC_REPORT",
            "evidence_grade": "EXCHANGE_SPECIFIC_SECONDARY",
            "evidence_summary": "ShareSansar reported that NEPSE share trading remained closed that day for Gyalpo Lhosar and Democracy Day.",
            "evidence_urls": "https://www.sharesansar.com/newsdetail/nepse-closes-for-gyalpo-lhosar-democracy-day",
            "remaining_requirement": "Obtain NEPSE primary notice or authenticated official calendar record before promotion.",
        },
        {
            "trading_date": "2015-12-04",
            "investigation_outcome": "FRIDAY_ODD_LOT_ONLY_SCHEDULE",
            "evidence_grade": "EXCHANGE_SCHEDULE_SECONDARY",
            "evidence_summary": "Historical NEPSE schedule allowed odd-lot trading only on Fridays before the February 2017 move to weekday odd-lot trading; this is not a regular index session and actual activity remains unauthenticated.",
            "evidence_urls": "https://www.sharesansar.com/newsdetail/sebon-acknowledges-odd-lot-trading;https://kathmandupost.com/money/2017/02/04/small-volume-trading-on-weekdays-too",
            "remaining_requirement": "Authenticate date-specific odd-lot floorsheet or NEPSE daily record; do not infer regular-session activity.",
        },
        {
            "trading_date": "2015-12-25",
            "investigation_outcome": "CHRISTMAS_PUBLIC_HOLIDAY_LIKELY_CLOSED",
            "evidence_grade": "OFFICIAL_BANK_HOLIDAY_CALENDAR",
            "evidence_summary": "Nepal Rastra Bank's 2015/16 holiday list identifies Christmas Day on this date; it was also a Friday, when only odd-lot trading was otherwise scheduled.",
            "evidence_urls": "https://www.nrb.org.np/contents/uploads/2019/12/Leave_at_2015-16AD_English1.pdf;https://www.sharesansar.com/newsdetail/sebon-acknowledges-odd-lot-trading",
            "remaining_requirement": "Find NEPSE-specific closure notice or authenticated exchange session record.",
        },
        {
            "trading_date": "2016-09-04",
            "investigation_outcome": "OPEN_PROVISIONAL",
            "evidence_grade": "INDEPENDENT_BASELINE_PLUS_DATE_SPECIFIC_MARKET_REPORT",
            "evidence_summary": "The pinned PR469 baseline marks the date verified_open; ShareSansar reported NIB's last traded price as of September 4, 2016.",
            "evidence_urls": "https://www.sharesansar.com/newsdetail/reminder-last-day-to-secure-41-dividend-of-nepal-investment-bank",
            "remaining_requirement": "Obtain official NEPSE index close or primary daily market record before promotion.",
        },
        {
            "trading_date": "2019-03-09",
            "investigation_outcome": "WEEKLY_CLOSED_SATURDAY",
            "evidence_grade": "OFFICIAL_INDEX_DATA_DESCRIPTION_IN_ACADEMIC_RESEARCH",
            "evidence_summary": "NEPSE's historical schedule was Sunday through Thursday; a study using official NEPSE closing-index data states Friday and Saturday were closed.",
            "evidence_urls": "https://tucds.edu.np/risk-behavior-of-different-weekdays-in-nepse-index/;https://journals.indexcopernicus.com/api/file/viewByFileId/2112749.pdf",
            "remaining_requirement": "Confirm against NEPSE primary calendar or authenticated session ledger before promotion.",
        },
        {
            "trading_date": "2021-03-08",
            "investigation_outcome": "UNRESOLVED_WOMENS_DAY_HOLIDAY_EXCHANGE_STATUS_UNCONFIRMED",
            "evidence_grade": "OFFICIAL_HOLIDAY_CALENDAR_ONLY",
            "evidence_summary": "NRB's 2077 calendar identifies International Women's Day; other calendar references specify leave for female employees only. No NEPSE-specific closure or official index record was located, and the Chukul-derived observations remain RAW_SOURCE_UNAVAILABLE.",
            "evidence_urls": "https://www.nrb.org.np/contents/uploads/2020/05/Design-NRB-Calendar-2077-26.pdf;https://topnepali.com/tools/public-holidays/2021",
            "remaining_requirement": "Obtain NEPSE-specific notice, official index close, or authenticated floorsheet. Keep UNKNOWN.",
        },
    ]
    for row in investigations:
        row.update(promotion_status="HOLD_NOT_PROMOTED", admitted_records="0")
    if [r["trading_date"] for r in investigations] != unresolved_dates:
        raise AssertionError("calendar investigation dates do not match the six unresolved source dates")
    investigation_fields = [
        "trading_date", "investigation_outcome", "evidence_grade", "evidence_summary",
        "evidence_urls", "remaining_requirement", "promotion_status", "admitted_records"
    ]
    investigation_path = OUT / "calendar_date_investigation_register.csv"
    write_csv(investigation_path, investigation_fields, investigations)

    identity_path = OUT / "identity_exception_register.csv"
    calendar_path = OUT / "calendar_review_exception_register.csv"
    manifest = {
        "schema_version": 1,
        "purpose": "Deterministic HOLD-only derived exception registers; no source row admission or repair.",
        "producer": {
            "repository": REPO, "head": HEAD,
            "identity_method": "tools/historical_recovery_review.py",
            "calendar_method": "tools/build_extension.py",
        },
        "source_artifacts": {
            "owner_collection_closure": {
                "repository": REPO,
                "pull_request": OWNER_CLOSURE_PR,
                "commit": OWNER_CLOSURE_COMMIT,
                "path": f"evidence/agent2_recovery/{OWNER_CLOSURE_NAME}",
                "git_blob_sha1": OWNER_CLOSURE_BLOB_SHA1,
                "sha256": sha(owner_closure_raw),
            },
            "original_recovery": {
                "artifact_id": ORIGINAL_ARTIFACT_ID,
                "sha256": ORIGINAL_ZIP_SHA256,
                "workflow_run_id": 47742772804,
            },
            "calendar_extension": {
                "artifact_id": EXTENSION_ARTIFACT_ID,
                "sha256": EXTENSION_ZIP_SHA256,
                "workflow_run_id": 47744304295,
            },
        },
        "input_commits": {
            "canonical_research_security_master_calendar": "49b9e8bf41611386372569fa4f5df5d51050f506",
            "turnover_overlay": "d1872f44ce27cd59aab06208ed36cc98404882fe",
        },
        "input_sha256": {
            "identity_recovery": recovery_manifest["input_sha256"],
            "calendar_extension": extension_manifest["input_sha256"],
        },
        "calendar_date_investigations": {
            "rows": len(investigations),
            "provisional_outcomes": {r["trading_date"]: r["investigation_outcome"] for r in investigations},
            "promotion_status": "HOLD_NOT_PROMOTED",
            "admitted_records": 0,
        },
        "methodology": {
            "identity": {
                "rule": "Use the pinned effective-dated security master. A candidate match requires one non-empty security_id valid for the observation trade_date; unresolved or conflicting identity rows are selected without rewriting the source observation.",
                "source_filter": "research_recovery_hold.csv rows where identity_review == UNRESOLVED_OR_CONFLICT",
                "source_file_sha256": sha(zf_read_member(original_zip, "research_recovery_hold.csv")),
                "rows": len(identity_rows),
            },
            "calendar": {
                "rule": "Use the pinned working calendar and independent PR469 baseline. The extension register classifies UNKNOWN where evidence is missing; this derived review selects all UNKNOWN observations plus all verified_exceptional_open observations for owner review.",
                "source_file_sha256": sha(zf_read_member(extension_zip, "extension-run-a/calendar_validation_register.csv")),
                "rows": len(review_rows),
                "class_counts": dict(sorted(counts.items())),
                "unresolved_dates": unresolved_dates,
            },
        },
        "outputs": {
            "identity_exception_register.csv": {"rows": len(identity_rows), "sha256": sha(identity_path.read_bytes())},
            "calendar_review_exception_register.csv": {"rows": len(review_rows), "sha256": sha(calendar_path.read_bytes())},
            "calendar_date_investigation_register.csv": {"rows": len(investigations), "sha256": sha(investigation_path.read_bytes())},
            OWNER_CLOSURE_NAME: {"rows": len(owner_closure["records"]), "sha256": sha(owner_closure_raw)},
        },
        "owner_closure_integration": {
            "owner_review": "CLOSED",
            "collection": "CLOSED",
            "recollect": False,
            "technical_certification": "NOT_ESTABLISHED",
            "canonical_admissions": 0,
            "records": [
                {"symbol": "MPFL", "security_id": "471", "trade_date": "2017-08-06",
                 "chart_provider": "ShareHub", "owner_accepted_turnover_npr": "6050",
                 "independently_certified": False, "admitted": False},
                {"symbol": "CYCL", "security_id": "8065", "trade_date": "2022-06-22",
                 "chart_provider": "NepseAlpha", "owner_accepted_turnover_npr": None,
                 "observed_turnover_npr": "5436.10",
                 "observed_turnover_scope": "ALL_RECOVERED_TRANSACTIONS_SEGMENT_UNVERIFIED",
                 "independently_certified": False, "admitted": False},
            ],
        },
        "controls": {
            "admitted_records": 0, "production": "HOLD", "ai_buy": "DISABLED",
            "all_rows_action": "HOLD", "all_rows_eligible": False,
            "publication_authentication": "UNVERIFIED", "additional_expenditure_usd": 0,
        },
    }
    (OUT / "derived_exception_registers_manifest.json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    sums = []
    for path in sorted(OUT.iterdir()):
        if path.is_file() and path.name != "SHA256SUMS.txt":
            sums.append(f"{sha(path.read_bytes())}  {path.name}")
    (OUT / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    print(json.dumps({
        "identity_rows": len(identity_rows),
        "calendar_rows": len(review_rows),
        "calendar_class_counts": dict(counts),
        "unresolved_dates": unresolved_dates,
        "manifest": manifest,
    }, sort_keys=True, indent=2))

def zf_read_member(zip_bytes: bytes, member: str) -> bytes:
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        return zf.read(member)

if __name__ == "__main__":
    main()
