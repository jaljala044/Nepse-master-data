#!/usr/bin/env python3
"""Agent 10 — corporate-action adjustment-factor safety gate (T06).

Pure validation logic shared by Agent 3's adjustment pipeline and
Agent 10's certification registers. A candidate adjustment is
REJECTED (fail-closed) when any of the following hold:

  * unit mis-scaling      — bonus factor computed from an
                            unverified/x100-ambiguous unit
  * reversed ratio        — merger swap direction contradicts the
                            verified acquirer/predecessor order
  * missing effective date— no ex/record/effective date evidence
  * duplicate adjustment  — same security_id + ex_date already
                            applied
  * superseded notice     — an older application_id for the same
                            symbol+fiscal_year carries different
                            amounts than the candidate
  * unverified approval   — filing remains DECLARED_UNATTESTED or
                            approval language absent where the
                            action type requires shareholder/
                            regulatory approval
  * look-ahead bias       — notice publication/added date is after
                            the data timestamp the factor would
                            adjust

This module never publishes adjusted prices; it only validates
candidate factor records. All checks are deterministic and side
effect free.
"""
from __future__ import annotations

APPROVAL_REQUIRED_KINDS = {
    "dividend", "bonus", "right", "merger", "stock_split",
    "agmc", "agm",
}


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate_adjustment(candidate: dict, context: dict) -> list:
    """Return a list of violation codes; empty list = acceptable.

    candidate keys:
      security_id, action_type, ex_date (or effective_date),
      factor (numeric adjustment multiplier or ratio tuple),
      unit_verified (bool), approval_status (str),
      application_id, symbol, fiscal_year,
      published_or_added_date (ISO), data_timestamp (ISO, optional)

    context keys:
      applied_keys (set of 'security_id|ex_date' already used),
      superseded_amounts (dict application_id -> amounts for same
                          symbol+fy), candidate_amounts (dict),
      verified_merger_direction (optional 'acquirer:predecessor'),
    """
    v = []

    # 1. unit verification
    if not candidate.get("unit_verified"):
        v.append("UNIT_UNVERIFIED")

    # 2. effective/ex date presence
    ex = candidate.get("ex_date") or candidate.get("effective_date")
    if not ex:
        v.append("MISSING_EFFECTIVE_DATE")

    # 3. duplicate adjustment
    key = f"{candidate.get('security_id')}|{ex}"
    if ex and key in (context.get("applied_keys") or set()):
        v.append("DUPLICATE_ADJUSTMENT")

    # 4. superseded notice
    sup = context.get("superseded_amounts") or {}
    app = candidate.get("application_id")
    camt = context.get("candidate_amounts") or {}
    for other_app, other_amt in sup.items():
        if other_app != app and other_amt != camt:
            v.append("SUPERSEDED_OR_CONFLICTING_NOTICE")
            break

    # 5. approval
    kind = (candidate.get("action_type") or "").lower()
    status = candidate.get("approval_status") or ""
    if kind in APPROVAL_REQUIRED_KINDS and \
            status != "VERIFIED_APPROVED":
        v.append("UNVERIFIED_APPROVAL")

    # 6. look-ahead bias
    pub = candidate.get("published_or_added_date")
    ts = context.get("data_timestamp") or \
        candidate.get("data_timestamp")
    if pub and ts and str(pub) > str(ts):
        v.append("LOOKAHEAD_BIAS")

    # 7. unit scaling sanity for bonus: factor must be consistent
    #    with declared percent (percent/100 + 1 for bonus shares)
    factor = candidate.get("factor")
    pct = candidate.get("declared_percent")
    if _num(factor) and _num(pct):
        expect = 1 + pct / 100.0
        if abs(factor - expect) > max(0.02, expect * 0.05):
            v.append("FACTOR_UNIT_MISMATCH")

    # 8. reversed merger ratio: candidate may declare
    #    'swap_ratio' as 'predecessor:successor' value; reject when
    #    direction contradicts verified order
    direction = context.get("verified_merger_direction")
    swap = candidate.get("swap_ratio_direction")
    if direction and swap and swap != direction:
        v.append("REVERSED_OR_UNVERIFIED_RATIO_DIRECTION")

    return v


def adjustment_eligible(candidate: dict, context: dict) -> bool:
    return not validate_adjustment(candidate, context)
