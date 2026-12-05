#!/usr/bin/env python3
"""Security-master runtime service (read-only).

Data inputs (all hash-bound at load time):
  - G12 effective-dated security master CSV (+ optional summary JSON)
  - certified trading calendar CSV
  - G13 lifecycle reassessment JSON (optional; supplies the
    symbols_still_unverified restriction set)

Every public method returns a plain dict suitable for JSON
serialization. Errors raise ServiceError with an HTTP-style code.
"""
import csv
import hashlib
import json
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


class SecurityMasterService:
    """Point-in-time, generation-scoped security-master reader."""

    def __init__(self, master_csv, calendar_csv=None, g13_json=None,
                 master_json=None):
        self.master_csv = Path(master_csv)
        self.master_sha256 = _sha256(self.master_csv)
        with open(self.master_csv, newline="", encoding="utf-8-sig") as f:
            self.rows = list(csv.DictReader(f))
        self.by_symbol = {r["symbol"]: r for r in self.rows}
        self.by_sid = {r["security_id"]: r for r in self.rows
                       if r["security_id"]}
        self.by_isin = {r["isin"]: r for r in self.rows if r["isin"]}
        # generation identity = artifact name + content digest
        self.generation = "g12-{}:{}".format(
            (master_json and json.loads(Path(master_json).read_text())
             .get("generated")) or "unknown",
            self.master_sha256[:12])
        self.master_summary = None
        if master_json and Path(master_json).exists():
            self.master_summary = json.loads(
                Path(master_json).read_text())

        self.calendar_rows = []
        self.calendar_sha256 = None
        if calendar_csv and Path(calendar_csv).exists():
            self.calendar_csv = Path(calendar_csv)
            self.calendar_sha256 = _sha256(self.calendar_csv)
            with open(self.calendar_csv, newline="",
                      encoding="utf-8-sig") as f:
                self.calendar_rows = list(csv.DictReader(f))

        self.unverified_symbols = set()
        self.g13_sha256 = None
        if g13_json and Path(g13_json).exists():
            self.g13_json = Path(g13_json)
            self.g13_sha256 = _sha256(self.g13_json)
            g13 = json.loads(self.g13_json.read_text())
            self.unverified_symbols = set(
                g13.get("symbols_still_unverified", []))

    # -- generation scoping -------------------------------------------------
    def check_generation(self, generation):
        """Raise GENERATION_MISMATCH when a caller pins a different
        security-master generation than the one loaded."""
        if generation and generation != self.generation \
                and not self.master_sha256.startswith(generation):
            raise ServiceError(
                409, "GENERATION_MISMATCH",
                "requested security-master generation does not match "
                "the loaded artifact",
                loaded=self.generation, requested=generation)
        return self.generation

    # -- helpers ------------------------------------------------------------
    @staticmethod
    def _match(row, as_of):
        """PIT membership test. effective_from is listing_date or first
        observed trade; effective_to is never populated (no fabricated
        delist dates) so delisted rows stay members with an explicit
        unknown-delisting flag."""
        ef = row.get("effective_from") or ""
        et = row.get("effective_to") or ""
        if ef and as_of < ef:
            return False, "EFFECTIVE_FROM_AFTER_AS_OF"
        if et and as_of >= et:
            return False, "EFFECTIVE_TO_BEFORE_AS_OF"
        return True, ""

    @staticmethod
    def _equity_eligible(row, as_of):
        return (row["instrument_class"] == "EQUITY"
                and bool(row.get("listing_date"))
                and row["listing_date"] <= as_of
                and row.get("snapshot_active_status") == "A")

    def _public_row(self, row, as_of=None):
        out = {k: row.get(k, "") for k in (
            "security_id", "symbol", "instrument_class", "isin",
            "listing_date", "effective_from", "effective_to",
            "snapshot_active_status", "first_observed_trade",
            "last_observed_trade", "lifecycle_class",
            "ticker_sid_conflicts", "evidence")}
        if as_of:
            member, why = self._match(row, as_of)
            out["point_in_time"] = {
                "as_of": as_of, "member": member,
                "exclusion_reason": why or None,
                "bounds_unknown": not bool(row.get("effective_from")),
                "equity_eligible": member and self._equity_eligible(
                    row, as_of)}
        return out

    # -- endpoints ----------------------------------------------------------
    def generation_info(self):
        return {
            "generation": self.generation,
            "master_csv_sha256": self.master_sha256,
            "master_rows": len(self.rows),
            "calendar_sha256": self.calendar_sha256,
            "g13_sha256": self.g13_sha256,
            "admitted_records": 0,
            "semantics": (self.master_summary or {}).get("semantics", "")}

    def search(self, query=None, limit=50, instrument_class=None,
               lifecycle=None, active_status=None, generation=None):
        self.check_generation(generation)
        q = (query or "").strip().lower()
        hits = []
        for r in self.rows:
            if instrument_class and r["instrument_class"] != \
                    instrument_class.upper():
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
        if symbol:
            r = self.by_symbol.get(symbol.upper())
            if r:
                return r
        if security_id:
            r = self.by_sid.get(str(security_id))
            if r:
                return r
        if isin:
            r = self.by_isin.get(isin.upper())
            if r:
                return r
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
        """Company-profile identity service: master identity plus
        certification restriction flags. Never clears gates."""
        self.check_generation(generation)
        r = self._resolve_identity(symbol, security_id, isin)
        sym = r["symbol"]
        restrictions = []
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
                    r.get("snapshot_active_status", ""),
                "listing_date": r.get("listing_date", ""),
                "first_observed_trade":
                    r.get("first_observed_trade", ""),
                "last_observed_trade":
                    r.get("last_observed_trade", ""),
                "effective_from": r.get("effective_from", ""),
                "effective_to": r.get("effective_to", "") or None,
                "evidence": r.get("evidence", ""),
                "certification": {
                    "g13_lifecycle_unverified":
                        sym in self.unverified_symbols,
                    "suspension_clearance": "UNVERIFIED",
                    "ca_clearance": "UNATTESTED",
                    "owner_authorization": "NOT_GRANTED",
                    "production_admission": "BLOCKED",
                    "restriction_codes": restrictions}},
            "admitted_records": 0}

    def status(self, symbol=None, security_id=None, isin=None,
               as_of=None, generation=None):
        """Listing / delisting / suspension status at a point in time.
        Snapshot D/S/I is reported as SNAPSHOT_* — never converted to a
        historical interval."""
        self.check_generation(generation)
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
            "suspension": {"state": ("SUSPENDED_SNAPSHOT"
                                     if active == "S" else "NOT_SUSPENDED"
                                     if active == "A" else "UNKNOWN"),
                           "interval": None},
            "instrument_class": r["instrument_class"],
            "snapshot_active_status": active or None,
            "admitted_records": 0}
        if as_of:
            member, why = self._match(r, as_of)
            out["point_in_time_member"] = member
            out["point_in_time_exclusion"] = why or None
        return out

    def universe(self, as_of, instrument="equity", certified_only=False,
                 limit=None, generation=None):
        """Historical point-in-time universe membership.

        instrument: equity | non_equity | all
        certified_only: restrict to equity_eligible PIT members
        """
        self.check_generation(generation)
        if not as_of:
            raise ServiceError(400, "VALIDATION",
                               "as_of date is required (YYYY-MM-DD)")
        want = {"equity": {"EQUITY"},
                "non_equity": {"DEBENTURE", "MUTUAL_FUND",
                               "PREFERENCE_SHARE", "OTHER_NON_EQUITY",
                               "PROMOTER_SHARE", "RIGHT"},
                "all": None}[instrument.lower()]
        members = []
        for r in self.rows:
            if want and r["instrument_class"] not in want:
                continue
            member, why = self._match(r, as_of)
            if not member:
                continue
            eq_ok = self._equity_eligible(r, as_of)
            if certified_only and not eq_ok:
                continue
            members.append({
                "symbol": r["symbol"],
                "security_id": r["security_id"],
                "instrument_class": r["instrument_class"],
                "lifecycle_class": r["lifecycle_class"],
                "equity_eligible": eq_ok,
                "temporal_bounds_unknown":
                    not bool(r.get("effective_from")),
                "delisting_date_unknown":
                    r.get("snapshot_active_status") == "D",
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
        """Certified trading-calendar API. Only verified_* statuses are
        certified sessions; everything else is reported, not assumed."""
        self.check_generation(generation)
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
