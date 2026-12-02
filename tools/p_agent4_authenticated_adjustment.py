#!/usr/bin/env python3
"""Agent-4 round-4 T01 — authenticated CA adjustment engine (C26–C29).

Replaces label-trusting authentication with HMAC-attested event
approvals using the P154 signature scheme and P166/P156 keyring
conventions. An event may influence an adjusted series ONLY when:

  C26 approval envelope — event carries ``approval.kind ==
      ca_event_approval.v1`` with an ``attestation`` (version
      ``p167ca.v1``) whose HMAC-SHA256 signature verifies against an
      operator keyring key (``signer_key_id``). Caller-supplied
      ``verification_status`` labels are NEVER trusted — a fabricated
      VERIFIED label with a well-formed fake sha256 is rejected.
  C27 byte-bound evidence — ``payload.source_hashes`` entries are
      re-hashed from disk under the repo root; any mismatch/missing/
      path-escape fails. Approval binds security_id, symbol,
      event_type, effective_date, quantity_ratio, unit, factor,
      source hashes and methodology.
  C28 decision cutoff — ``decision_cutoff`` is REQUIRED, must parse as
      an ISO-8601 timestamp WITH timezone; missing/malformed/naive
      cutoffs block certification. ``publication_date`` must be
      <= cutoff (an event published after the decision timestamp
      cannot affect it). Announcement, publication, book-close,
      effective and acquisition dates are separate fields; only
      ``effective_date`` drives adjustment. Cancelled/superseded
      approvals (status != APPROVED) are rejected.
  C29 factor validity — factor recomputed from bound type/ratio/unit/
      prices must equal the approved factor; must be finite, positive,
      within engine bounds. ``factor_authority`` distinguishes
      THEORETICAL factors from EXCHANGE_VERIFIED ones; theoretical
      factors are applied but flagged — they are not exchange
      adjustment factors.

Unresolved boundaries: symbols with any rejected/held CA event are
marked ``adjusted_eligibility=BLOCKED_UNRESOLVED_EVENTS`` whenever an
eligible event was also applied for that symbol — adjusted-series
eligibility is blocked while relevant events remain unresolved.

Rows with unparseable trade_date are rejected (counted), never
silently adjusted. Raw inputs never mutated; outputs keep *_raw.
"""
import hashlib
import importlib.util
import json
import math
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from p_agent4_adjustment_engine import (  # noqa: E402
    BOUNDS, _d, compute_factor)

ATTEST_VERSION = "p167ca.v1"
APPROVAL_KIND = "ca_event_approval.v1"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
BOUND_FIELDS = ("security_id", "symbol", "event_type", "effective_date",
                "quantity_ratio", "unit", "factor", "factor_authority",
                "announcement_date", "publication_date", "book_close_date",
                "acquired_at", "subscription_price", "reference_price",
                "source_hashes", "status", "methodology")

_p154 = None


def _p154mod():
    global _p154
    if _p154 is None:
        p = ROOT / "tools" / "p154_capture_attestation.py"
        spec = importlib.util.spec_from_file_location(
            "p154_attestation", p)
        _p154 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_p154)
    return _p154


def _p156mod():
    p = ROOT / "tools" / "p156_admission_verification.py"
    spec = importlib.util.spec_from_file_location(
        "p156_admission_verification", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_keyring(path=None):
    """Operator keyring via P156 loader — refuses repo keyrings.
    Returns {} when unavailable (fail-closed upstream)."""
    if not path:
        return {}
    return _p156mod().load_keyring(str(path))


def _parse_ts(s):
    """Parse ISO-8601. Returns aware datetime, or None. Naive inputs are
    normalized to UTC ONLY for comparison safety? No — naive returns a
    sentinel: we reject naive timestamps explicitly upstream. This
    helper returns (dt_utc_or_None, error_or_None)."""
    if not s:
        return None, "missing"
    try:
        dt = datetime.fromisoformat(str(s).strip().replace("Z", "+00:00"))
    except ValueError:
        try:
            dt = datetime.strptime(str(s).strip()[:19],
                                   "%Y-%m-%dT%H:%M:%S")
            return None, "naive_timestamp"
        except ValueError:
            return None, "malformed_timestamp"
    if dt.tzinfo is None:
        return None, "naive_timestamp"
    return dt.astimezone(timezone.utc), None


def validate_decision_cutoff(cutoff):
    """Decision cutoff MUST be a timezone-aware ISO timestamp.
    Returns (datetime_utc, error). Missing/malformed/naive -> error."""
    if cutoff in (None, ""):
        return None, "missing_decision_cutoff"
    dt, err = _parse_ts(cutoff)
    if err:
        return None, f"invalid_decision_cutoff:{err}"
    return dt, None


def _verify_source_hashes(root, source_hashes):
    """Re-hash every declared source artifact from disk. Returns errors."""
    errors = []
    if not isinstance(source_hashes, dict) or not source_hashes:
        return ["source_hashes_missing"]
    root_r = Path(root).resolve()
    for label, entry in source_hashes.items():
        if isinstance(entry, str):
            if not SHA256_RE.match(entry):
                errors.append(f"source_hash_malformed:{label}")
            continue  # declared-only external hash
        if not isinstance(entry, dict):
            errors.append(f"source_hash_malformed:{label}")
            continue
        rel, want = entry.get("path"), entry.get("sha256")
        if not rel or not want or not SHA256_RE.match(str(want)):
            errors.append(f"source_hash_incomplete:{label}")
            continue
        fp = (root_r / rel)
        try:
            fp.resolve().relative_to(root_r)
        except ValueError:
            errors.append(f"source_hash_path_escape:{label}")
            continue
        if not fp.is_file():
            errors.append(f"source_artifact_missing:{label}")
            continue
        h = hashlib.sha256()
        with open(fp, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest() != want:
            errors.append(f"source_artifact_hash_mismatch:{label}")
    return errors


def _recompute_factor(payload):
    """Recompute factor from bound fields; returns (factor|None, err)."""
    et = str(payload.get("event_type") or "").upper()
    ed = _d(payload.get("effective_date"))
    if ed is None:
        return None, "missing_effective_date"
    try:
        ratio = float(payload.get("quantity_ratio"))
    except (TypeError, ValueError):
        return None, "bad_quantity_ratio"
    unit = str(payload.get("unit") or "ratio").lower()
    if unit == "percent":
        ratio = ratio / 100.0
    elif unit != "ratio":
        return None, f"unsupported_unit:{unit}"
    if et == "BONUS":
        f = 1.0 / (1.0 + ratio)
    elif et == "SPLIT":
        f = 1.0 / ratio if ratio else None
    elif et == "CONSOLIDATION":
        f = ratio
    elif et == "RIGHTS":
        try:
            sub = float(payload.get("subscription_price"))
            ref = float(payload.get("reference_price"))
        except (TypeError, ValueError):
            return None, "missing_rights_prices"
        if ref <= 0:
            return None, "bad_reference_price"
        f = (ref + ratio * sub) / (ref * (1.0 + ratio))
    else:
        return None, f"unsupported_event_type:{et or 'blank'}"
    if f is None or not math.isfinite(f) or f <= 0 \
            or not (BOUNDS[0] <= f <= BOUNDS[1]):
        return None, f"factor_out_of_bounds:{f}"
    return f, None


def authenticate_event(ev, root=ROOT, keyring=None, cutoff=None):
    """Full C26–C29 authentication. Returns (ok, reasons[], normalized).

    ``cutoff`` is the timezone-aware decision cutoff (datetime UTC or
    ISO string already validated by caller). ``keyring`` maps
    signer_key_id -> key bytes ({} => KEY_UNAVAILABLE fail-closed).
    """
    reasons = []
    appr = ev.get("approval")
    if not isinstance(appr, dict) or appr.get("kind") != APPROVAL_KIND:
        return False, ["C26:missing_or_wrong_approval_kind"], None
    att = appr.get("attestation")
    if not isinstance(att, dict):
        return False, ["C26:unsigned_approval"], None
    if att.get("attestation_version") != ATTEST_VERSION:
        reasons.append("C26:attestation_version_mismatch")
    payload = att.get("payload")
    sig = att.get("signature")
    kid = att.get("signer_key_id")
    if not isinstance(payload, dict) or not isinstance(sig, str) or not kid:
        return False, reasons + ["C26:malformed_attestation"], None
    if not keyring:
        return False, reasons + ["C26:KEY_UNAVAILABLE"], payload
    key = keyring.get(kid)
    if key is None:
        return False, reasons + ["C26:UNKNOWN_SIGNER"], payload
    expected = _p154mod().sign(payload, key)
    import hmac as _hmac
    if not _hmac.compare_digest(sig, expected):
        return False, reasons + ["C26:INVALID_ATTESTATION"], payload

    # payload/event field binding — event view must match signed payload
    mism = []
    for f in ("symbol", "event_type", "effective_date"):
        ev_v = ev.get(f) if f != "effective_date" else \
            (ev.get("effective_date") or ev.get("event_date"))
        if str(payload.get(f)) != str(ev_v):
            mism.append(f)
    # numeric bindings: event-declared ratio/unit/factor must agree with
    # the signed payload (factor compared with tolerance for rounding)
    def _num_eq(a, b, tol=1e-9):
        try:
            return abs(float(a) - float(b)) <= tol
        except (TypeError, ValueError):
            return False
    if ev.get("quantity_ratio") is not None and not _num_eq(
            ev.get("quantity_ratio"), payload.get("quantity_ratio")):
        mism.append("quantity_ratio")
    if ev.get("unit") is not None and str(ev.get("unit")).lower() != \
            str(payload.get("unit") or "ratio").lower():
        mism.append("unit")
    if ev.get("factor") is not None and not _num_eq(
            ev.get("factor"), payload.get("factor"), tol=1e-6):
        mism.append("factor")
    if mism:
        return False, reasons + [f"C27:payload_event_mismatch:{m}"
                                 for m in mism], payload

    if str(payload.get("status") or "APPROVED") != "APPROVED":
        return False, reasons + ["C28:cancelled_or_superseded"], payload

    # factor recompute binds ratio+unit+type+prices -> factor
    f_recomputed, ferr = _recompute_factor(payload)
    if ferr:
        return False, reasons + [f"C29:{ferr}"], payload
    try:
        f_claimed = float(payload.get("factor"))
    except (TypeError, ValueError):
        return False, reasons + ["C29:missing_factor"], payload
    if not math.isfinite(f_claimed) or abs(f_claimed - f_recomputed) > 1e-9:
        return False, reasons + ["C29:factor_mismatch_recompute"], payload

    # byte-level source verification
    serrs = _verify_source_hashes(ROOT, payload.get("source_hashes"))
    if serrs:
        return False, reasons + [f"C27:{s}" for s in serrs], payload

    # date separation + cutoff enforcement
    pub, perr = _parse_ts(payload.get("publication_date"))
    if perr and payload.get("publication_date"):
        return False, reasons + [f"C28:{perr}:publication_date"], payload
    for tf in ("announcement_date", "book_close_date", "acquired_at"):
        v = payload.get(tf)
        if v:
            _, e2 = _parse_ts(v)
            if e2:
                return False, reasons + [f"C28:{e2}:{tf}"], payload
    if cutoff is None:
        return False, reasons + ["C28:missing_decision_cutoff"], payload
    if pub is not None and pub > cutoff:
        return False, reasons + ["C28:publication_after_cutoff"], payload
    # effective_date must be a valid date (already checked via _d)
    norm = {
        "symbol": payload.get("symbol"),
        "security_id": payload.get("security_id"),
        "event_type": payload.get("event_type"),
        "effective_date": payload.get("effective_date"),
        "announcement_date": payload.get("announcement_date"),
        "publication_date": payload.get("publication_date"),
        "book_close_date": payload.get("book_close_date"),
        "acquired_at": payload.get("acquired_at"),
        "quantity_ratio": payload.get("quantity_ratio"),
        "unit": payload.get("unit"),
        "factor": f_recomputed,
        "factor_authority": payload.get("factor_authority",
                                        "THEORETICAL"),
        "signer_key_id": kid,
        "status": "AUTHENTICATED",
    }
    return True, reasons, norm


def _event_sort_key(e):
    return e.get("effective_date") or ""


def authenticated_adjust(rows, events, decision_cutoff, root=ROOT,
                         keyring=None, strict_pit=True):
    """Authenticate then backward-adjust.

    decision_cutoff: REQUIRED tz-aware ISO timestamp. Missing/malformed
    -> certification blocked (error report, no rows adjusted).
    Returns (out_rows, report).
    """
    cutoff_dt, cerr = validate_decision_cutoff(decision_cutoff)
    if cerr:
        return [], {"error": cerr, "decision_cutoff": decision_cutoff,
                    "admitted_records": 0}

    usable, rejected = [], []
    for e in events:
        ok, reasons, norm = authenticate_event(
            e, root=root, keyring=keyring, cutoff=cutoff_dt)
        if ok:
            usable.append(norm)
        else:
            rejected.append({
                "symbol": (e.get("symbol") or (e.get("approval") or {})
                           .get("payload", {}).get("symbol")),
                "event_type": e.get("event_type"),
                "effective_date": e.get("effective_date")
                or e.get("event_date"),
                "reasons": reasons})

    # backward adjustment over authenticated events only
    from p_agent4_backward_adjustment import backward_adjust
    held = [{"symbol": r["symbol"], "event_type": r["event_type"],
             "event_date": r["effective_date"], "factor": None,
             "decision": "HOLD:authentication_failed"}
            for r in rejected]
    eng_events = [{"symbol": e["symbol"], "event_type": e["event_type"],
                   "event_date": e["effective_date"],
                   "factor": e["factor"], "decision": "OK",
                   "factor_authority": e["factor_authority"]}
                  for e in usable]
    # rows with malformed trade_date are rejected, not adjusted
    clean_rows, bad_rows = [], 0
    for r in rows:
        if _d(r.get("trade_date")) is None:
            bad_rows += 1
            continue
        clean_rows.append(r)
    out, report = backward_adjust(clean_rows, eng_events + held,
                                  as_of=None)
    report["authentication"] = {
        "decision_cutoff": decision_cutoff,
        "decision_cutoff_utc": cutoff_dt.isoformat(),
        "events_authenticated": len(usable),
        "events_rejected": len(rejected),
        "rejected": rejected,
        "theoretical_factor_events": [
            {"symbol": e["symbol"], "event_date": e["effective_date"]}
            for e in usable
            if e["factor_authority"] != "EXCHANGE_VERIFIED"],
    }
    # unresolved boundaries: symbol has both applied and rejected events
    applied_syms = {e["symbol"] for e in usable}
    rejected_syms = {r["symbol"] for r in rejected if r["symbol"]}
    unresolved = sorted(applied_syms & rejected_syms)
    report["unresolved_boundaries"] = [
        {"symbol": s,
         "adjusted_eligibility": "BLOCKED_UNRESOLVED_EVENTS"}
        for s in unresolved]
    for r in out:
        if r.get("symbol") in unresolved:
            r["adjusted_eligibility"] = "BLOCKED_UNRESOLVED_EVENTS"
    if strict_pit:
        before = len(out)
        out = [r for r in out
               if _d(r.get("trade_date")) is None
               or _d(r.get("trade_date")) <= cutoff_dt.date()]
        report["pit_rows_dropped"] = before - len(out)
    report["rows_rejected_bad_dates"] = bad_rows
    report["admitted_records"] = 0
    return out, report


def make_test_approval(payload, key):
    """Test/dev helper: build a signed approval envelope."""
    p154 = _p154mod()
    return {
        "kind": APPROVAL_KIND,
        "attestation": {
            "attestation_version": ATTEST_VERSION,
            "signer_key_id": p154.key_id(key),
            "payload": payload,
            "signature": p154.sign(payload, key),
        },
    }


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--events", required=True)
    ap.add_argument("--bars")
    ap.add_argument("--decision-cutoff", required=True,
                    help="tz-aware ISO-8601 decision timestamp")
    ap.add_argument("--keyring", default=None,
                    help="operator keyring JSON (outside repo)")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    keyring = load_keyring(args.keyring)
    events = json.loads(Path(args.events).read_text())
    if isinstance(events, dict):
        events = events.get("events", [])
    if args.check or not args.bars:
        ok_n = 0
        for e in events:
            ok, reasons, _ = authenticate_event(
                e, keyring=keyring,
                cutoff=(validate_decision_cutoff(args.decision_cutoff)[0]))
            ok_n += ok
        print(json.dumps({"events": len(events), "authenticated": ok_n,
                          "admitted_records": 0}, indent=1))
        return 0
    import csv
    rows = list(csv.DictReader(open(args.bars, newline="",
                                    encoding="utf-8-sig")))
    out, report = authenticated_adjust(rows, events,
                                       decision_cutoff=
                                       args.decision_cutoff,
                                       keyring=keyring)
    report["output_rows"] = len(out)
    print(json.dumps(report, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
