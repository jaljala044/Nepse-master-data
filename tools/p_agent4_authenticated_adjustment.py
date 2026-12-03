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
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from p_agent4_adjustment_engine import (  # noqa: E402
    BOUNDS, _d, compute_factor)

ATTEST_VERSION = "p167ca.v1"
SUPPORTED_ATTEST_VERSIONS = {ATTEST_VERSION}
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
    """Re-hash every declared source artifact from disk. Returns errors.

    C36/C37: hash-only strings are NOT accepted for certified
    adjustment — every entry must resolve to accessible original
    source bytes under root whose sha256 matches."""
    errors = []
    if not isinstance(source_hashes, dict) or not source_hashes:
        return ["source_hashes_missing"]
    root_r = Path(root).resolve()
    for label, entry in source_hashes.items():
        if isinstance(entry, str):
            # declared-only hash: no accessible bytes -> reject
            errors.append(f"source_bytes_inaccessible:{label}")
            continue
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


def _dect(s):
    """Strict Decimal parse; None on failure."""
    try:
        v = Decimal(str(s).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None
    return v if v.is_finite() else None


def _recompute_factor(payload):
    """Recompute factor from bound fields using Decimal arithmetic
    (C57). Returns (Decimal factor|None, err)."""
    et = str(payload.get("event_type") or "").upper()
    if _d(payload.get("effective_date")) is None:
        return None, "missing_effective_date"
    ratio = _dect(payload.get("quantity_ratio"))
    if ratio is None:
        return None, "bad_quantity_ratio"
    if ratio <= 0:
        return None, "nonpositive_quantity_ratio"  # C43/G
    unit = str(payload.get("unit") or "ratio").lower()
    if unit == "percent":
        ratio = ratio / Decimal("100")
    elif unit != "ratio":
        return None, f"unsupported_unit:{unit}"
    one = Decimal("1")
    if et == "BONUS":
        f = one / (one + ratio)
    elif et == "SPLIT":
        f = one / ratio
    elif et == "CONSOLIDATION":
        f = ratio
    elif et == "RIGHTS":
        sub = _dect(payload.get("subscription_price"))
        ref = _dect(payload.get("reference_price"))
        if sub is None or sub <= 0:
            return None, "invalid_subscription_price"  # C43/G
        if ref is None or ref <= 0:
            return None, "bad_reference_price"
        f = (ref + ratio * sub) / (ref * (one + ratio))
    else:
        return None, f"unsupported_event_type:{et or 'blank'}"
    if f is None or not f.is_finite() or f <= 0 \
            or not (Decimal(str(BOUNDS[0])) <= f
                    <= Decimal(str(BOUNDS[1]))):
        return None, f"factor_out_of_bounds:{f}"
    return f, None


def authenticate_event(ev, root=ROOT, keyring=None, cutoff=None,
                       signer_registry=None):
    """Full C26–C57 authentication. Returns (ok, reasons[], normalized).

    ``cutoff`` is the timezone-aware decision cutoff (datetime UTC or
    ISO string already validated by caller). ``keyring`` maps
    signer_key_id -> key bytes ({} => KEY_UNAVAILABLE fail-closed).
    ``signer_registry`` is an optional trusted external authorization
    registry: {"revoked_key_ids": [...], "scopes": {kid: {"symbols":
    [...]}}} — revocation is enforced regardless of the signed
    payload's own revoked flag.
    """
    reasons = []
    appr = ev.get("approval")
    if not isinstance(appr, dict) or appr.get("kind") != APPROVAL_KIND:
        return False, ["C26:missing_or_wrong_approval_kind"], None
    att = appr.get("attestation")
    if not isinstance(att, dict):
        return False, ["C26:unsigned_approval"], None
    if att.get("attestation_version") not in SUPPORTED_ATTEST_VERSIONS:
        return False, [f"C48:unsupported_attestation_version:"
                       f"{att.get('attestation_version')}"], None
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
    # trusted external authorization registry: revocation + scope are
    # enforced regardless of what the signed payload claims (C49/G)
    if isinstance(signer_registry, dict):
        if kid in set(signer_registry.get("revoked_key_ids") or []):
            return False, reasons + ["C49:signer_revoked_by_registry"], \
                payload
        reg_scope = (signer_registry.get("scopes") or {}).get(kid)
        if isinstance(reg_scope, dict) and \
                reg_scope.get("symbols") is not None and \
                payload.get("symbol") not in reg_scope["symbols"]:
            return False, reasons + [
                "C49:signer_scope_excludes_symbol_registry"], payload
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

    # C40: explicit signed approval status — APPROVED required verbatim
    if payload.get("status") != "APPROVED":
        return False, reasons + ["C40:approval_not_approved:" +
                                 str(payload.get("status"))], payload
    # C41: revocation + expiry + signer scope
    if payload.get("revoked"):
        return False, reasons + ["C41:approval_revoked"], payload
    exp, eerr = _parse_ts(payload.get("expires_at"))
    if payload.get("expires_at") and (eerr or
                                    (cutoff is not None and exp <= cutoff)):
        return False, reasons + ["C41:approval_expired"], payload
    scope = payload.get("signer_scope")
    if isinstance(scope, dict) and scope.get("symbols") is not None:
        if payload.get("symbol") not in scope["symbols"]:
            return False, reasons + ["C41:signer_scope_excludes_symbol"], \
                payload
    # security identity must be bound (C42)
    if not payload.get("security_id"):
        return False, reasons + ["C42:missing_security_id"], payload
    # acquisition timestamp is REQUIRED — evidence without a recorded
    # acquisition time cannot establish historical availability (C51)
    if not payload.get("acquired_at"):
        return False, reasons + ["C51:missing_acquisition_timestamp"], \
            payload

    # factor recompute binds ratio+unit+type+prices -> factor (Decimal)
    f_recomputed, ferr = _recompute_factor(payload)
    if ferr:
        return False, reasons + [f"C29:{ferr}"], payload
    f_claimed = _dect(payload.get("factor"))
    if f_claimed is None:
        return False, reasons + ["C29:missing_factor"], payload
    if abs(f_claimed - f_recomputed) > Decimal("1e-9"):
        return False, reasons + ["C29:factor_mismatch_recompute"], payload

    # byte-level source verification
    serrs = _verify_source_hashes(ROOT, payload.get("source_hashes"))
    if serrs:
        return False, reasons + [f"C27:{s}" for s in serrs], payload

    # C39: publication timestamp REQUIRED and <= cutoff; acquisition
    # timestamp must also be <= cutoff (evidence availability cutoff)
    if cutoff is None:
        return False, reasons + ["C28:missing_decision_cutoff"], payload
    pub_raw = payload.get("publication_date")
    if not pub_raw:
        return False, reasons + ["C39:missing_publication_timestamp"], \
            payload
    pub, perr = _parse_ts(pub_raw)
    if perr:
        return False, reasons + [f"C39:{perr}:publication_date"], payload
    if pub > cutoff:
        return False, reasons + ["C28:publication_after_cutoff"], payload
    acq, aerr = _parse_ts(payload.get("acquired_at"))
    if payload.get("acquired_at") and (aerr or acq > cutoff):
        return False, reasons + ["C39:evidence_acquired_after_cutoff"], \
            payload
    for tf in ("announcement_date", "book_close_date"):
        v = payload.get(tf)
        if v:
            _, e2 = _parse_ts(v)
            if e2:
                return False, reasons + [f"C28:{e2}:{tf}"], payload
    # effective date: valid, not future-effective vs cutoff, and a
    # plausible NEPSE trading weekday (Sun-Thu; Fri/Sat rejected)
    eff = _d(payload.get("effective_date"))
    if eff is None:
        return False, reasons + ["C18:missing_or_invalid_effective_date"], \
            payload
    if eff > cutoff.date():
        return False, reasons + ["C44:future_effective_event"], payload
    if eff.weekday() in (4, 5):  # Fri/Sat — NEPSE never trades
        return False, reasons + ["C44:effective_date_non_trading_weekday"], \
            payload
    # effective_date must be a valid date (already checked via _d)
    # C55/I: EXCHANGE_VERIFIED requires authenticated exchange evidence
    # (its own byte-verified source hashes). Otherwise downgrade to
    # THEORETICAL — never let a label upgrade authority.
    authority = payload.get("factor_authority", "THEORETICAL")
    authority_note = None
    if str(authority).upper() == "EXCHANGE_VERIFIED":
        exch = payload.get("exchange_evidence")
        if not isinstance(exch, dict) or not exch.get("source_hashes"):
            authority = "THEORETICAL"
            authority_note = "exchange_evidence_missing_downgraded"
        else:
            eerrs = _verify_source_hashes(
                ROOT, exch["source_hashes"])
            if eerrs:
                authority = "THEORETICAL"
                authority_note = "exchange_evidence_unverified:" + \
                    ";".join(eerrs[:3])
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
        "factor_authority": authority,
        "authority_note": authority_note,
        "signer_key_id": kid,
        "status": "AUTHENTICATED",
    }
    return True, reasons, norm


def _event_sort_key(e):
    return e.get("effective_date") or ""


def _valid_ohlc(r):
    """Finite positive OHLC with candle geometry (C56). Returns bool."""
    vals = {}
    for k in ("open", "high", "low", "close"):
        v = _dect(r.get(k))
        if v is None or v <= 0:
            return False
        vals[k] = v
    if not (vals["high"] >= vals["low"]
            and vals["high"] >= vals["open"]
            and vals["high"] >= vals["close"]
            and vals["low"] <= vals["open"]
            and vals["low"] <= vals["close"]):
        return False
    return True


def _row_source_bytes_ok(r, root):
    """C52/E: a row carrying ``source_id`` must also carry
    ``source_bytes`` {"path","sha256"} that re-hashes from disk.
    Rows with only a provenance_ref string remain research-grade."""
    if not r.get("source_id"):
        return True, None
    sb = r.get("source_bytes")
    if not isinstance(sb, dict) or not sb.get("path") \
            or not sb.get("sha256"):
        return False, "source_id_without_verified_bytes"
    fp = (Path(root).resolve() / str(sb["path"]))
    try:
        fp.resolve().relative_to(Path(root).resolve())
    except ValueError:
        return False, "source_bytes_path_escape"
    if not fp.is_file():
        return False, "source_bytes_missing"
    h = hashlib.sha256()
    with open(fp, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    if h.hexdigest() != sb["sha256"]:
        return False, "source_bytes_hash_mismatch"
    return True, None


def authenticated_adjust(rows, events, decision_cutoff, root=ROOT,
                         keyring=None, signer_registry=None,
                         strict_pit=True):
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
            e, root=root, keyring=keyring, cutoff=cutoff_dt,
            signer_registry=signer_registry)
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

    # C45: dedupe identical authenticated events — same
    # (security_id, event_type, effective_date, factor) applies once
    n_before_dedupe = len(usable)
    seen_ev, deduped = set(), []
    for e in usable:
        k = (str(e.get("security_id")), e["event_type"],
             e["effective_date"], str(e["factor"]))
        if k not in seen_ev:
            seen_ev.add(k)
            deduped.append(e)
    n_deduped = n_before_dedupe - len(deduped)
    usable = deduped

    # C48/H: conflicting authenticated approvals for the SAME corporate
    # action (same security_id+symbol+event_type+effective_date) with
    # DIFFERENT factors -> quarantine the whole group; never multiply
    # both factors.
    groups = {}
    for e in usable:
        groups.setdefault((str(e.get("security_id")), e["symbol"],
                           e["event_type"], e["effective_date"]),
                          []).append(e)
    quarantined, kept = [], []
    for key, evs in groups.items():
        facs = {str(e["factor"]) for e in evs}
        if len(facs) > 1:
            quarantined.extend(evs)
        else:
            kept.extend(evs)
    usable = kept
    for e in quarantined:
        rejected.append({
            "symbol": e["symbol"], "event_type": e["event_type"],
            "effective_date": e["effective_date"],
            "reasons": ["C48:conflicting_approvals_quarantined"]})
    n_quarantined = len(quarantined)

    # Decimal-based backward adjustment; rows must bind to the event's
    # security identity and carry provenance; availability cutoff
    # enforced per row.
    by_sid, by_name = {}, {}
    for e in usable:
        ed = _d(e["effective_date"])
        if ed is not None and ed <= cutoff_dt.date():
            sid = str(e.get("security_id") or "")
            if sid:
                by_sid.setdefault(sid, []).append(e)
            by_name.setdefault(e["symbol"], []).append(e)
    for v in list(by_sid.values()) + list(by_name.values()):
        v.sort(key=_event_sort_key)

    clean_rows, bad_rows, unbound_rows = [], 0, 0
    missing_avail = missing_sid = bad_ohlc = bad_src = 0
    out = []
    for r in rows:
        td = _d(r.get("trade_date"))
        if td is None:
            bad_rows += 1
            continue
        # C50/C53: availability timestamp REQUIRED for certified
        # adjustment — a historical price observation without a
        # recorded availability time cannot be certified.
        avail = r.get("available_at") or r.get("captured_at")
        if not avail:
            missing_avail += 1
            continue
        adt, aerr = _parse_ts(avail)
        if aerr or (adt is not None and adt > cutoff_dt):
            bad_rows += 1
            continue
        # C54/D: verified security identity required; symbol-only rows
        # are permitted ONLY when explicitly labelled research use.
        if not str(r.get("security_id") or "") \
                and not r.get("research_use"):
            missing_sid += 1
            continue
        # C52/E: source_id requires byte-verified source evidence.
        sok, serr = _row_source_bytes_ok(r, root)
        if not sok:
            bad_src += 1
            continue
        # C56: finite positive OHLC with valid candle geometry.
        if not _valid_ohlc(r):
            bad_ohlc += 1
            continue
        nr = dict(r)
        # identity binding: security_id rows bind by sid; symbol-only
        # rows bind by symbol and are flagged weaker binding
        row_sid = str(r.get("security_id") or "")
        if row_sid:
            evs = by_sid.get(row_sid)
            binding = "security_id"
        else:
            evs = by_name.get(str(r.get("symbol") or ""))
            binding = "symbol_only_research"
        if evs and td is not None:
            row_sym = str(r.get("symbol") or "")
            if row_sym:
                evs = [e for e in evs if e["symbol"] == row_sym]
            prod = Decimal("1")
            used = []
            for e in evs:
                ed = _d(e["effective_date"])
                # row must not postdate the event's effective date for
                # backward adjustment of pre-event bars only
                if ed is not None and td < ed:
                    prod *= Decimal(str(e["factor"]))
                    used.append(e)
            if used:
                # require provenance for certified adjustment
                if not (r.get("provenance_ref") or r.get("source_id")):
                    unbound_rows += 1
                    out.append(nr)
                    continue
                for k in ("open", "high", "low", "close"):
                    try:
                        v = Decimal(str(r.get(k)))
                    except (InvalidOperation, TypeError, ValueError):
                        v = None
                    if v is not None:
                        nr[k + "_raw"] = r.get(k)
                        nr[k] = str((v * prod).quantize(
                            Decimal("0.0001")))
                nr["adjustment_factor_cum"] = str(prod.normalize())
                nr["adjustment_events"] = ";".join(
                    f'{e["event_type"]}@{e["effective_date"]}'
                    for e in used)
                nr["factor_authority"] = ";".join(sorted(
                    {e["factor_authority"] for e in used}))
                nr["identity_binding"] = binding
        out.append(nr)
    report = {
        "as_of": None,
        "events_applied": sorted({(e["symbol"], e["effective_date"],
                                   e["event_type"], e["factor"])
                                  for e in usable}),
        "events_deduplicated": n_deduped,
        "events_quarantined_conflicting": n_quarantined,
        "rows_adjusted": sum(1 for r in out if "close_raw" in r),
        "admitted_records": 0,
    }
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
        "cancelled_or_superseded_preserved": [
            r for r in rejected
            if any("not_approved" in x or "revoked" in x or "expired" in x
                   for x in r["reasons"])],
    }
    # unresolved boundaries: ANY symbol with a rejected CA event is
    # ineligible for adjusted series even if nothing was applied (F)
    applied_syms = {e["symbol"] for e in usable}
    rejected_syms = {r["symbol"] for r in rejected if r["symbol"]}
    unresolved = sorted(rejected_syms)
    report["unresolved_boundaries"] = [
        {"symbol": s,
         "adjusted_eligibility": "BLOCKED_UNRESOLVED_EVENTS",
         "had_authenticated_event": s in applied_syms}
        for s in unresolved]
    for r in out:
        sym = r.get("symbol")
        if sym in unresolved:
            r["adjusted_eligibility"] = "BLOCKED_UNRESOLVED_EVENTS"
    if strict_pit:
        before = len(out)
        out = [r for r in out
               if _d(r.get("trade_date")) is None
               or _d(r.get("trade_date")) <= cutoff_dt.date()]
        report["pit_rows_dropped"] = before - len(out)
    report["rows_rejected"] = {
        "bad_dates_or_availability": bad_rows,
        "missing_availability_timestamp": missing_avail,
        "missing_security_identity": missing_sid,
        "invalid_ohlc_geometry": bad_ohlc,
        "source_id_without_verified_bytes": bad_src,
        "unbound_provenance": unbound_rows,
    }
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
    ap.add_argument("--signer-registry", default=None,
                    help="trusted external signer registry JSON "
                         "(revoked_key_ids, scopes)")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    keyring = load_keyring(args.keyring)
    registry = None
    if args.signer_registry:
        registry = json.loads(Path(args.signer_registry).read_text())
    events = json.loads(Path(args.events).read_text())
    if isinstance(events, dict):
        events = events.get("events", [])
    if args.check or not args.bars:
        ok_n = 0
        for e in events:
            ok, reasons, _ = authenticate_event(
                e, keyring=keyring,
                cutoff=(validate_decision_cutoff(args.decision_cutoff)[0]),
                signer_registry=registry)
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
                                       keyring=keyring,
                                       signer_registry=registry)
    report["output_rows"] = len(out)
    print(json.dumps(report, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
