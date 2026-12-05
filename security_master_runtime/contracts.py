#!/usr/bin/env python3
"""API contracts for the security-master runtime service.

Agent-9.1 consumes `CONTRACTS` / `openapi_fragment()` for registration
and schema validation. All endpoints are GET, read-only, and return
`admitted_records: 0`.

Generation pinning: every endpoint accepts `generation` (query param)
or the `X-Security-Master-Generation` header. A mismatch returns
HTTP 409 GENERATION_MISMATCH.
"""

_IDENTITY = {
    "type": "object",
    "required": ["symbol", "security_id", "instrument_class",
                 "lifecycle_class"],
    "properties": {
        "symbol": {"type": "string"},
        "security_id": {"type": "string"},
        "isin": {"type": "string"},
        "instrument_class": {"type": "string",
                             "enum": ["EQUITY", "DEBENTURE",
                                      "MUTUAL_FUND", "PREFERENCE_SHARE",
                                      "OTHER_NON_EQUITY",
                                      "PROMOTER_SHARE", "RIGHT",
                                      "UNCLASSIFIED"]},
        "lifecycle_class": {"type": "string"},
        "listing_date": {"type": "string", "format": "date",
                         "nullable": True},
        "effective_from": {"type": "string"},
        "effective_to": {"type": "string", "nullable": True},
        "snapshot_active_status": {"type": "string",
                                   "enum": ["A", "D", "S", "I", ""]},
        "first_observed_trade": {"type": "string"},
        "last_observed_trade": {"type": "string"},
        "ticker_sid_conflicts": {"type": "string"},
        "evidence": {"type": "string"},
        "point_in_time": {"type": "object", "nullable": True}},
}

ERRORS = {
    "400": {"error": "VALIDATION",
            "meaning": "missing/invalid parameter (e.g. as_of)"},
    "404": {"error": "UNKNOWN_IDENTITY | NOT_FOUND",
            "meaning": "unresolved identity or unmatched route — "
                       "unresolved identities are preserved, never "
                       "guessed"},
    "409": {"error": "GENERATION_MISMATCH",
            "meaning": "requested generation != loaded artifact"},
    "503": {"error": "CALENDAR_UNAVAILABLE",
            "meaning": "no certified calendar loaded"},
}

CONTRACTS = {
    "GET /v1/securities/search": {
        "summary": "Security search by symbol/ISIN substring with "
                   "class/lifecycle/status filters",
        "params": {"q": "string?", "limit": "int 1-500 (default 50)",
                   "instrument_class": "enum?", "lifecycle": "string?",
                   "status": "A|D|S|I?", "generation": "string?"},
        "response": {"query": "string", "count": "int",
                     "total_matches": "int",
                     "results": [_IDENTITY],
                     "admitted_records": 0}},
    "GET /v1/securities/{symbol}": {
        "summary": "Instrument identity lookup by symbol",
        "params": {"symbol": "path", "generation": "string?"},
        "response": {"identity": _IDENTITY, "admitted_records": 0}},
    "GET /v1/securities/{symbol}/profile": {
        "summary": "Company-profile identity service with certification "
                   "restriction flags (suspension UNVERIFIED, CA "
                   "UNATTESTED, owner NOT_GRANTED always)",
        "params": {"symbol": "path", "generation": "string?"},
        "response": {"profile": "object(identity + certification)",
                     "admitted_records": 0}},
    "GET /v1/securities/{symbol}/status": {
        "summary": "Listing/delisting/suspension status; snapshot D/S/I "
                   "reported as *_SNAPSHOT — never a fabricated "
                   "interval; optional as_of PIT membership",
        "params": {"symbol": "path", "as_of": "YYYY-MM-DD?",
                   "generation": "string?"},
        "response": {"symbol": "string", "listing_date": "date|null",
                     "listed_at_as_of": "bool",
                     "delisting": "object(state,delist_date=null,note)",
                     "suspension": "object(state,interval=null)",
                     "instrument_class": "string",
                     "point_in_time_member": "bool?",
                     "admitted_records": 0}},
    "GET /v1/securities/identity": {
        "summary": "Identity resolution by symbol | security_id | isin "
                   "(at least one required)",
        "params": {"symbol": "string?", "security_id": "string?",
                   "isin": "string?", "generation": "string?"},
        "response": {"identity": _IDENTITY, "admitted_records": 0}},
    "GET /v1/universe": {
        "summary": "Historical point-in-time universe membership; "
                   "delisted rows stay members flagged "
                   "delisting_date_unknown (no fabricated delist dates)",
        "params": {"as_of": "YYYY-MM-DD (required)",
                   "instrument": "equity|non_equity|all (default equity)",
                   "certified_only": "true|false",
                   "limit": "int?", "generation": "string?"},
        "response": {"as_of": "date", "member_count": "int",
                     "members": ["object(symbol,security_id,"
                                 "instrument_class,lifecycle_class,"
                                 "equity_eligible,"
                                 "delisting_date_unknown,"
                                 "membership_basis)"],
                     "admitted_records": 0}},
    "GET /v1/calendar": {
        "summary": "Certified trading calendar; certified=true only for "
                   "verified_* statuses — missing sessions are never "
                   "assumed holidays",
        "params": {"from": "YYYY-MM-DD?", "to": "YYYY-MM-DD?",
                   "status": "prefix?", "generation": "string?"},
        "response": {"sessions": ["object(date,status,certified,"
                                  "source_id,evidence_uri,"
                                  "raw_evidence_sha256)"],
                     "count": "int", "admitted_records": 0}},
    "GET /v1/master/generation": {
        "summary": "Loaded security-master generation identity + input "
                   "hashes",
        "params": {},
        "response": {"generation": "string", "master_csv_sha256":
                     "sha256", "master_rows": "int",
                     "calendar_sha256": "sha256|null",
                     "g13_sha256": "sha256|null",
                     "admitted_records": 0}},
}

ERROR_SCHEMA = {"error": "string", "message": "string"}


def openapi_fragment():
    """Minimal OpenAPI 3.0 fragment for Agent-9.1 registration."""
    paths = {}
    for key, c in CONTRACTS.items():
        method, path = key.split(" ", 1)
        params = [{"name": n, "in": ("path" if n == "symbol"
                                     else "query"),
                   "required": n == "symbol" or n == "as_of",
                   "schema": {"type": "string"}}
                  for n in c["params"]]
        paths.setdefault(path, {})[method.lower()] = {
            "summary": c["summary"], "parameters": params,
            "responses": {"200": {"description": "OK"},
                          "default": {"description": "error",
                                      "content": {
                                          "application/json": {
                                              "schema": ERROR_SCHEMA}}}}}
    return {"openapi": "3.0.3",
            "info": {"title": "Nepse Security Master Runtime",
                     "version": "1.0.0",
                     "description": "Read-only research security-master "
                                    "API. admitted_records=0."},
            "paths": paths}
