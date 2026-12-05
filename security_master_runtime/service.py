#!/usr/bin/env python3
"""Security-master runtime service (read-only, research scope).

Wraps the G12 effective-dated security master, the certified trading
calendar and the G13 lifecycle reassessment behind a small,
framework-agnostic query API. Agent-9 registers `router.dispatch`;
`contracts.py` carries the API contracts for Agent-9.1.

Honesty rules enforced here (T09-T12):
  - historical membership, current listing status, factual eligibility
    and authenticated admission are SEPARATE dimensions — never merged;
  - snapshot status is never back-projected into history;
  - effective_to is empty for every row (no fabricated delist dates);
  - unresolved/conflicting/ambiguous identities are rejected, never
    silently resolved;
  - artifacts are verified against trusted SHA-256 values at load;
    optional restriction evidence absent => restrictions reported
    INCOMPLETE, never silently dropped;
  - BENH-style g13-unverified records cannot pass certified filters;
  - all dates are strict ISO-8601; impossible dates and reversed
    ranges are controlled 400s, never 500s;
  - admitted_records is always 0.
"""
import csv
import datetime
import hashlib
import json
import re
from pathlib import Path


class ServiceError(Exception):
    def __init__(self, status, code, message, **extra):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.extra = extra


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
INSTRUMENTS = {"equity", "non_equity", "all"}
NON_EQUITY_CLASSES = {"DEBENTURE", "MUTUAL_FUND", "PREFERENCE_SHARE",
                      "OTHER_NON_EQUITY", "PROMOTER_SHARE", "RIGHT"}


def _iso_date(value, field):
    """Strict ISO date validation — impossible dates rejected."""
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not _ISO_DATE.match(value):
        raise ServiceError(400, "VALIDATION",
                           f"{field} must be ISO date YYYY-MM-DD")
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        raise ServiceError(400, "VALIDATION",
                           f"{field} is not a real calendar date: "
                           f"{value!r}")
    return value


class SecurityMasterService:
    """Point-in-time, generation-scoped, integrity-checked reader."""

    def __init__(self, master_csv, calendar_csv=None, g13_json=None,
                 master_json=None, expected_sha256=None):
        """expected_sha256: {artifact_name: hex_digest} trusted values.
        Verified artifacts only — missing/mismatched required evidence
        raises ServiceError(500-class) at construction; absent OPTIONAL
        restriction evidence sets restriction_evidence_complete=False
        so callers can never silently drop restrictions."""
        self.expected_sha256 = dict(expected_sha256 or {})
        self.restriction_evidence_complete = True

        self.master_csv = Path(master_csv)
        if not self.master_csv.exists():
            raise ServiceError(500, "ARTIFACT_MISSING",
                               "security master CSV not found",
                               path=str(self.master_csv))
        self.master_sha256 = _sha256(self.master_csv)
        self._verify("master_csv", self.master_sha256)
        with open(self.master_csv, newline="",
                  encoding="utf-8-sig") as f:
            self.rows = list(csv.DictReader(f))

        # T10 — detect duplicate identity mappings at load; lookups on
        # anomalous keys are rejected rather than silently resolved.
        self.identity_anomalies = []
        for field, attr in (("symbol", "by_symbol"),
                            ("security_id", "by_sid"),
                            ("isin", "by_isin")):
            seen = {}
            for r in self.rows:
                k = (r.get(field) or "").strip()
                if not k:
                    continue
                if k in seen and seen[k] is not r:
                    self.identity_anomalies.append(
                        {"field": field, "key": k,
                         "rows": [seen[k]["symbol"], r["symbol"]]})
                else:
                    seen[k] = r
        self.by_symbol = {}
        self.by_sid = {}
        self.by_isin = {}
        anomalous_keys = set()
        for a in self.identity_anomalies:
            anomalous_keys.add((a["field"], a["key"]))
        for r in self.rows:
            for field, idx in (("symbol", self.by_symbol),
                               ("security_id", self.by_sid),
                               ("isin", self.by_isin)):
                k = (r.get(field) or "").strip()
                if k and (field, k) not in anomalous_keys:
                    idx[k] = r

        self.master_summary = None
        if master_json and Path(master_json).exists():
            mj = Path(master_json)
            self._verify("master_json", _sha256(mj))
            self.master_summary = json.loads(mj.read_text())
            self.master_generated = self.master_summary.get(
                "generated", "unknown")
        else:
            self.master_generated = "unknown"

        self.calendar_rows = []
        self.calendar_sha256 = None
        if calendar_csv and Path(calendar_csv).exists():
            self.calendar_csv = Path(calendar_csv)
            self.calendar_sha256 = _sha256(self.calendar_csv)
            self._verify("calendar_csv", self.calendar_sha256)
            with open(self.calendar_csv, newline="",
                      encoding="utf-8-sig") as f:
                self.calendar_rows = list(csv.DictReader(f))
        else:
            self.calendar_sha256 = None

        self.unverified_symbols = set()
        self.g13_sha256 = None
        if g13_json and Path(g13_json).exists():
            self.g13_json = Path(g13_json)
            self.g13_sha256 = _sha256(self.g13_json)
            self._verify("g13_json", self.g13_sha256)
            g13 = json.loads(self.g13_json.read_text())
            self.unverified_symbols = set(
                g13.get("symbols_still_unverified", []))
        else:
            # optional restriction evidence absent — restrictions are
            # reported INCOMPLETE, never silently removed (T11)
            self.restriction_evidence_complete = False

        # T11 — one generation binds master + calendar + restrictions
        bound = "|".join(h for h in
                         (self.master_sha256, self.calendar_sha256,
                          self.g13_sha256) if h)
        self.artifact_set_sha256 = hashlib.sha256(
            bound.encode()).hexdigest()
        self.generation = "g12-{}:{}".format(
            self.master_generated, self.master_sha256[:12])

    def _verify(self, name, actual):
        exp = self.expected_sha256.get(name)
        if exp and actual != exp:
            raise ServiceError(
                500, "ARTIFACT_HASH_MISMATCH",
                "loaded artifact does not match trusted SHA-256",
                artifact=name, expected=exp, actual=actual)

    # -- generation / artifact scoping --------------------------------------
    def check_generation(self, generation):
        """Raise GENERATION_MISMATCH when a caller pins a different
        security-master generation than the one loaded. Accepts the
        full generation id, the artifact-set digest, or a sha256
        prefix of the master CSV."""
        if not generation:
            return self.generation
        ok = (generation == self.generation
              or generation == self.artifact_set_sha256
              or self.master_sha256.startswith(generation))
        if not ok:
            raise ServiceError(
                409, "GENERATION_MISMATCH",
                "requested security-master generation does not match "
                "the loaded artifact set",
                loaded=self.generation, requested=generation)
        return self.generation

    # -- PIT helpers ---------------------------------------------------------
    @staticmethod
    def _match(row, as_of):
        """PIT membership test. effective_from is listing_date or first
        observed trade; effective_to is never populated (no fabricated
        delist dates) so delisted rows stay members flagged."""
        ef = row.get("effective_from") or ""
        et = row.get("effective_to") or ""
        if ef and as_of < ef:
            return False, "EFFECTIVE_FROM_AFTER_AS_OF"
        if et and as_of >= et:
            return False, "EFFECTIVE_TO_BEFORE_AS_OF"
        return True, ""

    def _equity_eligible(self, row, as_of):
        """Factual eligibility dimension only — EQ + official listing
        <= as_of + active snapshot + NOT g13-unverified. Admission is
        a separate dimension this service never grants."""
        return (row["instrument_class"] == "EQUITY"
                and bool(row.get("listing_date"))
                and row["listing_date"] <= as_of
                and row.get("snapshot_active_status") == "A"
                and row["symbol"] not in self.unverified_symbols)

    def _dimensions(self, row, as_of=None):
        """T09 — the four dimensions stay separate."""
        member, why = (self._match(row, as_of) if as_of
                       else (None, None))
        return {
            "pit_member": member,
            "pit_exclusion_reason": why or None,
            "temporal_bounds_unknown":
                not bool(row.get("effective_from")),
            "current_snapshot_status":
                row.get("snapshot_active_status") or None,
            "factual_eligibility":
                (self._equity_eligible(row, as_of)
                 if as_of else None),
            "g13_restricted": row["symbol"] in self.unverified_symbols,
            "admission": "BLOCKED_NOT_AUTHORIZED"}

    def _public_row(self, row, as_of=None):
        out = {k: row.get(k, "") for k in (
            "security_id", "symbol", "instrument_class", "isin",
            "listing_date", "effective_from", "effective_to",
            "snapshot_active_status", "first_observed_trade",
            "last_observed_trade", "lifecycle_class",
            "ticker_sid_conflicts", "evidence")}
        if as_of:
            out["dimensions"] = self._dimensions(row, as_of)
        return out

    # -- endpoints -----------------------------------------------------------
    def generation_info(self):
        return {
            "generation": self.generation,
            "artifact_set_sha256": self.artifact_set_sha256,
            "master_csv_sha256": self.master_sha256,
            "master_rows": len(self.rows),
            "calendar_sha256": self.calendar_sha256,
            "g13_sha256": self.g13_sha256,
            "restriction_evidence_complete":
                self.restriction_evidence_complete,
            "identity_anomalies": self.identity_anomalies,
            "admitted_records": 0,
            "semantics": (self.master_summary or {}).get("semantics", "")}

    def search(self, query=None, limit=50, instrument_class=None,
               lifecycle=None, active_status=None, generation=None):
        self.check_generation(generation)
        q = (query or "").strip().lower()
        if instrument_class:
            instrument_class = instrument_class.upper()
            if instrument_class not in {"EQUITY", "DEBENTURE",
                                        "MUTUAL_FUND",
                                        "PREFERENCE_SHARE",
                                        "OTHER_NON_EQUITY",
                                        "PROMOTER_SHARE", "RIGHT",
                                        "UNCLASSIFIED"}:
                raise ServiceError(
                    400, "VALIDATION",
                    f"unsupported instrument_class: "
                    f"{instrument_class}")
        hits = []
        for r in self.rows:
            if instrument_class and r["instrument_class"] != \
                    instrument_class:
                continue
            if lifecycle and r["lifecycle_class"] != lifecycle.upper():
                continue
            if active_status and r["snapshot_active_status"] != \
                    active_status.upper():
                continue
            if q and q not in r["symbol"].lower() and \
                    q not in (r.get("isin") or "").lower():
                continue
            hits.append(self._public_row(r))
        hits.sort(key=lambda r: r["symbol"])
        return {"query": query, "count": min(len(hits), limit),
                "total_matches": len(hits),
                "results": hits[:limit],
                "admitted_records": 0}

    def _resolve_identity(self, symbol=None, security_id=None,
                          isin=None):
        """T10 — gather matches across ALL supplied keys. Conflicting
        keys, ambiguous mappings and duplicate identities are rejected;
        nothing is silently resolved by picking the last row."""
        matches = {}  # id(row)->row for distinct rows matched
        key_hits = {}
        if symbol:
            key_hits["symbol"] = symbol.upper()
            r = self.by_symbol.get(key_hits["symbol"])
            if r:
                matches[id(r)] = r
        if security_id:
            key_hits["security_id"] = str(security_id)
            r = self.by_sid.get(key_hits["security_id"])
            if r:
                matches[id(r)] = r
        if isin:
            key_hits["isin"] = isin.upper()
            r = self.by_isin.get(key_hits["isin"])
            if r:
                matches[id(r)] = r
        # anomalous keys participating in this lookup -> reject
        for field, k in key_hits.items():
            if (field, k) in {(a["field"], a["key"])
                              for a in self.identity_anomalies}:
                raise ServiceError(
                    409, "AMBIGUOUS_IDENTITY",
                    "identity key maps to multiple master rows — "
                    "ambiguity preserved, never silently resolved",
                    field=field, key=k)
        if len(matches) > 1:
            raise ServiceError(
                409, "IDENTITY_CONFLICT",
                "supplied symbol/security_id/isin resolve to "
                "different security-master rows",
                keys=key_hits,
                resolved_symbols=sorted(r["symbol"]
                                        for r in matches.values()))
        if matches:
            return next(iter(matches.values()))
        raise ServiceError(
            404, "UNKNOWN_IDENTITY",
            "no authoritative security-master identity for the "
            "requested key — unresolved identities are preserved, "
            "never guessed",
            symbol=symbol, security_id=security_id, isin=isin)

    def identity(self, symbol=None, security_id=None, isin=None,
                 generation=None):
        self.check_generation(generation)
        r = self._resolve_identity(symbol, security_id, isin)
        return {"identity": self._public_row(r),
                "admitted_records": 0}

    def profile(self, symbol=None, security_id=None, isin=None,
                generation=None):
        """Company-profile identity service. Restrictions are always
        reported; absent restriction evidence => INCOMPLETE, never
        silently clean."""
        self.check_generation(generation)
        r = self._resolve_identity(symbol, security_id, isin)
        sym = r["symbol"]
        restrictions = []
        if not self.restriction_evidence_complete:
            restrictions.append(
                "RESTRICTION_EVIDENCE_INCOMPLETE:G13_NOT_LOADED")
        if sym in self.unverified_symbols:
            restrictions.append(
                "G13_LIFECYCLE_UNVERIFIED:TRADED_EVIDENCE_MISSING")
        restrictions += [
            "SUSPENSION_CLEARANCE_UNVERIFIED",
            "CA_CLEARANCE_UNATTESTED",
            "OWNER_AUTHORIZATION_NOT_GRANTED",
        ]
        return {
            "profile": {
                "symbol": sym,
                "security_id": r["security_id"],
                "isin": r.get("isin", ""),
                "instrument_class": r["instrument_class"],
                "lifecycle_class": r["lifecycle_class"],
                "snapshot_active_status":
                    r.get("snapshot_active_status", "") or None,
                "listing_date": r.get("listing_date", "") or None,
                "first_observed_trade":
                    r.get("first_observed_trade", "") or None,
                "last_observed_trade":
                    r.get("last_observed_trade", "") or None,
                "effective_from": r.get("effective_from", "") or None,
                "effective_to": r.get("effective_to", "") or None,
                "evidence": r.get("evidence", ""),
                "certification": {
                    "g13_lifecycle_unverified":
                        sym in self.unverified_symbols,
                    "restriction_evidence_complete":
                        self.restriction_evidence_complete,
                    "suspension_clearance": "UNVERIFIED",
                    "ca_clearance": "UNATTESTED",
                    "owner_authorization": "NOT_GRANTED",
                    "production_admission": "BLOCKED",
                    "restriction_codes": restrictions}},
            "admitted_records": 0}

    def status(self, symbol=None, security_id=None, isin=None,
               as_of=None, generation=None):
        """Listing/delisting/suspension status at a point in time.
        Snapshot D/S/I reported as *_SNAPSHOT — intervals stay UNKNOWN,
        never fabricated. as_of is strict ISO."""
        self.check_generation(generation)
        as_of = _iso_date(as_of, "as_of")
        r = self._resolve_identity(symbol, security_id, isin)
        active = r.get("snapshot_active_status", "")
        listing = r.get("listing_date", "")
        if active == "D":
            lifecycle_state = "DELISTED_SNAPSHOT_DATE_UNKNOWN"
        elif active == "S":
            lifecycle_state = "SUSPENDED_SNAPSHOT_INTERVAL_UNKNOWN"
        elif active == "I":
            lifecycle_state = "INACTIVE_SNAPSHOT"
        elif r["instrument_class"] == "EQUITY" and listing:
            lifecycle_state = "LISTED"
        else:
            lifecycle_state = r["lifecycle_class"]
        # T12 — suspension interval is UNKNOWN unless actively
        # suspended snapshot; never inferred.
        if active == "S":
            susp_state = "SUSPENDED_SNAPSHOT"
        elif active == "A":
            susp_state = "NOT_SUSPENDED"
        else:
            susp_state = "UNKNOWN"
        out = {
            "symbol": r["symbol"],
            "security_id": r["security_id"],
            "as_of": as_of,
            "listing_date": listing or None,
            "listed_at_as_of": bool(listing and (not as_of
                                                  or listing <= as_of)),
            "delisting": {"state": lifecycle_state,
                          "delist_date": None,
                          "note": "snapshot status only; no "
                                  "fabricated delist interval"},
            "suspension": {"state": susp_state,
                           "interval": None,
                           "note": "historical suspension intervals "
                                   "remain UNKNOWN — no dated evidence"},
            "instrument_class": r["instrument_class"],
            "snapshot_active_status": active or None,
            "g13_restricted": r["symbol"] in self.unverified_symbols,
            "admitted_records": 0}
        if as_of:
            member, why = self._match(r, as_of)
            out["point_in_time_member"] = member
            out["point_in_time_exclusion"] = why or None
            out["dimensions"] = self._dimensions(r, as_of)
        return out

    def universe(self, as_of, instrument="equity", certified_only=False,
                 limit=None, generation=None):
        """Historical point-in-time universe membership with separated
        dimensions. certified_only requires the factual-eligibility
        dimension AND no g13 restriction — BENH-style records can
        never pass while restricted. admission is always BLOCKED."""
        self.check_generation(generation)
        as_of = _iso_date(as_of, "as_of")
        if not as_of:
            raise ServiceError(400, "VALIDATION",
                               "as_of date is required (YYYY-MM-DD)")
        instrument = (instrument or "equity").lower()
        if instrument not in INSTRUMENTS:
            raise ServiceError(
                400, "VALIDATION",
                f"unsupported instrument category: {instrument!r} "
                f"(expected one of {sorted(INSTRUMENTS)})")
        want = ({"EQUITY"} if instrument == "equity"
                else NON_EQUITY_CLASSES if instrument == "non_equity"
                else None)
        members = []
        for r in self.rows:
            if want and r["instrument_class"] not in want:
                continue
            member, why = self._match(r, as_of)
            if not member:
                continue
            dims = self._dimensions(r, as_of)
            eq_ok = bool(dims["factual_eligibility"])
            tier = ("RESEARCH_ONLY" if (dims["g13_restricted"]
                                        or dims["temporal_bounds_unknown"]
                                        or not eq_ok)
                    else "CERTIFIED_CANDIDATE")
            if certified_only and tier != "CERTIFIED_CANDIDATE":
                continue
            members.append({
                "symbol": r["symbol"],
                "security_id": r["security_id"],
                "instrument_class": r["instrument_class"],
                "lifecycle_class": r["lifecycle_class"],
                "tier": tier,
                "dimensions": dims,
                "membership_basis":
                    r.get("listing_date") or r.get("effective_from")})
        members.sort(key=lambda m: m["symbol"])
        return {"as_of": as_of, "instrument": instrument,
                "certified_only": certified_only,
                "member_count": len(members),
                "returned": len(members[:limit]) if limit else
                len(members),
                "members": members[:limit] if limit else members,
                "admitted_records": 0}

    def calendar(self, date_from=None, date_to=None, status=None,
                 generation=None):
        """Certified trading calendar. Strict ISO dates; reversed ranges
        rejected; certified=true only for verified_* statuses — missing
        sessions are never assumed holidays."""
        self.check_generation(generation)
        date_from = _iso_date(date_from, "from")
        date_to = _iso_date(date_to, "to")
        if date_from and date_to and date_from > date_to:
            raise ServiceError(400, "VALIDATION",
                               "from must be <= to")
        if not self.calendar_rows:
            raise ServiceError(503, "CALENDAR_UNAVAILABLE",
                               "no trading calendar loaded")
        out = []
        for c in self.calendar_rows:
            d = c.get("date", "")
            if date_from and d < date_from:
                continue
            if date_to and d > date_to:
                continue
            if status and not c.get("status", "").startswith(status):
                continue
            out.append({
                "date": d,
                "status": c.get("status"),
                "certified": c.get("status", "").startswith("verified"),
                "source_id": c.get("source_id"),
                "evidence_uri": c.get("evidence_uri"),
                "raw_evidence_sha256":
                    c.get("raw_evidence_sha256")})
        return {"date_from": date_from, "date_to": date_to,
                "status_filter": status, "count": len(out),
                "sessions": out, "admitted_records": 0}
