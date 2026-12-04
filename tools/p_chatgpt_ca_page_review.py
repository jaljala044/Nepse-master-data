"""Apply exact-application AI page-review overrides, retaining original OCR.
No event admission or adjustment factor is authorized by this module.
"""
import hashlib
import json
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / "evidence/p_chatgpt_ca_page_review_2026-12-04.json"
RAW = ROOT / "evidence/p_agent4_unit_verification_2026-12-03.json"
OUT = ROOT / "evidence/p_agent4_unit_verification_page_review_2026-12-04.json"


def load_review(root=ROOT):
    root = Path(root)
    review = json.loads((root / REVIEW.relative_to(ROOT)).read_text())
    if review["admitted_records"] != 0 or review["production_activation"] is not False:
        raise ValueError("page_review_cannot_authorize_admission")
    pages = {}
    for p in review["pages"]:
        path = (root / p["path"]).resolve()
        if not path.is_relative_to(root.resolve()) or path.name != p["file"]:
            raise ValueError("unsafe_page_path")
        raw = path.read_bytes()
        if len(raw) != p["bytes"] or hashlib.sha256(raw).hexdigest() != p["sha256"]:
            raise ValueError("page_digest_mismatch")
        if p["file"] in pages:
            raise ValueError("duplicate_page")
        pages[p["file"]] = p
    for item in review["distribution_reviews"] + review["merger_reviews"]:
        if item["page"] not in pages or item["actionable"] is not False:
            raise ValueError("invalid_review_binding")
    for item in review["distribution_reviews"]:
        if (Decimal(item["paid_up_capital_npr"]) * Decimal(item["bonus_percent"]) / 100
                != Decimal(item["bonus_amount_npr"])):
            raise ValueError("bonus_capital_reconciliation_failed")
    return review


def apply_reviews(raw, review):
    """Match exact symbol, application, FY and source hash, then exact declared values."""
    from copy import deepcopy
    out = deepcopy(raw)
    expected = {}
    for item in review["distribution_reviews"]:
        key = (item["symbol"], item["application_id"], item["fy"], item["app_source_sha256"])
        if key in expected:
            raise ValueError("duplicate_review_key")
        expected[key] = item
    seen = set()
    for row in out["results"]:
        key = (row.get("symbol"), row.get("application_id"), row.get("fy"), row.get("source_sha256"))
        if key not in expected:
            continue
        if key in seen:
            raise ValueError("duplicate_filing_key")
        item = expected[key]
        ratios = row["ratios"]
        if (Decimal(str(ratios.get("dividends_notice.bonusShare"))) != Decimal(item["bonus_percent"])
                or Decimal(str(ratios.get("dividends_notice.cashDividend"))) != Decimal(item["cash_percent"])):
            raise ValueError("reviewed_app_values_changed")
        row["original_ocr_unit_checks"] = deepcopy(row["unit_checks"])
        row["unit_checks"].update({"bonus_direct_pct_match": True,
                                   "bonus_x100_pct_match": False,
                                   "div_direct_pct_match": True})
        row["page_review"] = deepcopy(item)
        row["verification_status"] = "AI_PAGE_TRANSCRIBED_REVIEW_REQUIRED"
        row["actionable"] = False
        seen.add(key)
    if seen != set(expected):
        raise ValueError("reviewed_application_missing_or_changed")
    out.update({"artifact": "p_agent4_unit_verification_page_review",
                "page_review_source": str(REVIEW.relative_to(ROOT)),
                "page_review_count": len(seen),
                "semantics": "Original OCR candidates preserved. Exact filing page transcriptions supersede the OCR unit hypotheses only; no independent attestation, effective event, adjustment or admission.",
                "admitted_records": 0, "production_activation": False})
    return out


if __name__ == "__main__":
    review = load_review()
    result = apply_reviews(json.loads(RAW.read_text()), review)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print("Page review applied:", result["page_review_count"], "restricted filings")
