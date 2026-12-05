#!/usr/bin/env python3
"""API contracts for the security-master runtime service (T14).

Agent-9.1 consumes `CONTRACTS` / `openapi_fragment()` for registration
and schema validation. All endpoints are GET, read-only, and return
`admitted_records: 0`.

Generation pinning: every endpoint accepts `generation` (query param)
or the `X-Security-Master-Generation` header. Accepted values: the
`generation` id, the `artifact_set_sha256` digest, or a master-CSV
sha256 prefix. Mismatch -> HTTP 409 GENERATION_MISMATCH.

Artifact integrity (T11): the service MUST be constructed with
`expected_sha256` trusted digests for master_csv / calendar_csv /
g13_json. Mismatch -> ARTIFACT_HASH_MISMATCH at load; missing master
-> ARTIFACT_MISSING. Absent optional g13 -> restriction_evidence_
complete=false and RESTRICTION_EVIDENCE_INCOMPLETE codes — restrictions
are never silently dropped.
"""

_DIMENSIONS = {
    "type": "object",
    "description": "T09 separated dimensions — never merged",
    "properties": {
        "pit_member": {"type": ["boolean", "null"]},
        "pit_exclusion_reason": {"type": ["string", "null"]},
        "temporal_bounds_unknown": {"type": "boolean"},
        "current_snapshot_status": {"type": ["string", "null"]},
        "factual_eligibility": {"type": ["boolean", "null"]},
        "g13_restricted": {"type": "boolean"},
        "admission": {"const": "BLOCKED_NOT_AUTHORIZED"}},
}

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
        "effective_from": {"type": "string", "nullable": True},
        "effective_to": {"type": "string", "nullable": True},
        "snapshot_active_status": {"type": "string",
                                   "enum": ["A", "D", "S", "I", ""]},
        "first_observed_trade": {"type": "string"},
        "last_observed_trade": {"type": "string"},
        "ticker_sid_conflicts": {"type": "string"},
        "evidence": {"type": "string"},
        "dimensions": {"allOf": [_DIMENSIONS], "nullable": True}},
}

ERRORS = {
    "400": {"error": "VALIDATION",
            "meaning": "missing/invalid parameter — strict ISO dates, "
                       "impossible dates, reversed ranges and "
                       "unsupported instrument categories all return "
                       "controlled 400, never 500"},
    "404": {"error": "UNKNOWN_IDENTITY | NOT_FOUND",
            "meaning": "unresolved identity or unmatched route — "
                       "unresolved identities are preserved, never "
                       "guessed"},
    "409": {"error": "GENERATION_MISMATCH | IDENTITY_CONFLICT | "
                     "AMBIGUOUS_IDENTITY",
            "meaning": "generation/artifact-set mismatch; supplied "
                       "symbol+security_id+isin resolving to different "
                       "rows; or a key mapping to multiple rows — "
                       "ambiguity preserved, never silently resolved"},
    "500": {"error": "ARTIFACT_MISSING | ARTIFACT_HASH_MISMATCH | "
                     "INTERNAL_ERROR",
            "meaning": "trusted artifact absent/tampered, or "
                       "controlled internal error"},
    "503": {"error": "CALENDAR_UNAVAILABLE",
            "meaning": "no certified calendar loaded"},
}

CONTRACTS = {
    "GET /v1/securities/search": {
        "summary": "Security search by symbol/ISIN substring with "
                   "class/lifecycle/status filters",
        "params": {"q": "string?", "limit": "int 1-500 (default 50)",
                   "instrument_class": "EQUITY|DEBENTURE|MUTUAL_FUND|"
                   "PREFERENCE_SHARE|OTHER_NON_EQUITY|PROMOTER_SHARE|"
                   "RIGHT|UNCLASSIFIED?",
                   "lifecycle": "string?", "status": "A|D|S|I?",
                   "generation": "string?"},
        "response": {"query": "string", "count": "int",
                     "total_matches": "int",
                     "results": [_IDENTITY],
                     "admitted_records": 0}},
    "GET /v1/securities/{symbol}": {
        "summary": "Instrument identity lookup by symbol",
        "params": {"symbol": "path", "generation": "string?"},
        "response": {"identity": _IDENTITY, "admitted_records": 0}},
    "GET /v1/securities/{symbol}/profile": {
        "summary": "Company-profile identity service; restrictions "
                   "always reported — absent g13 evidence yields "
                   "RESTRICTION_EVIDENCE_INCOMPLETE, never clean",
        "params": {"symbol": "path", "generation": "string?"},
        "response": {"profile": "object(identity + certification{"
                     "g13_lifecycle_unverified,"
                     "restriction_evidence_complete,"
                     "suspension_clearance=UNVERIFIED,"
                     "ca_clearance=UNATTESTED,"
                     "owner_authorization=NOT_GRANTED,"
                     "production_admission=BLOCKED,"
                     "restriction_codes[]})",
                     "admitted_records": 0}},
    "GET /v1/securities/{symbol}/status": {
        "summary": "Listing/delisting/suspension status; snapshot D/S/I "
                   "as *_SNAPSHOT — intervals stay UNKNOWN; optional "
                   "strict-ISO as_of PIT membership + dimensions",
        "params": {"symbol": "path", "as_of": "YYYY-MM-DD?",
                   "generation": "string?"},
        "response": {"symbol": "string", "listing_date": "date|null",
                     "listed_at_as_of": "bool",
                     "delisting": "object(state,delist_date=null)",
                     "suspension": "object(state in "
                     "SUSPENDED_SNAPSHOT|NOT_SUSPENDED|UNKNOWN,"
                     "interval=null)",
                     "g13_restricted": "bool",
                     "dimensions": _DIMENSIONS,
                     "admitted_records": 0}},
    "GET /v1/securities/identity": {
        "summary": "Identity resolution by symbol | security_id | isin. "
                   "Conflicting keys -> 409 IDENTITY_CONFLICT; "
                   "ambiguous/duplicate mappings -> 409 "
                   "AMBIGUOUS_IDENTITY",
        "params": {"symbol": "string?", "security_id": "string?",
                   "isin": "string?", "generation": "string?"},
        "response": {"identity": _IDENTITY, "admitted_records": 0}},
    "GET /v1/universe": {
        "summary": "Historical PIT universe membership with separated "
                   "dimensions. tier=CERTIFIED_CANDIDATE requires "
                   "factual_eligibility AND no g13 restriction; "
                   "everything else is RESEARCH_ONLY. certified_only "
                   "excludes restricted/unbounded records — BENH cannot "
                   "pass while restricted. admission always "
                   "BLOCKED_NOT_AUTHORIZED",
        "params": {"as_of": "YYYY-MM-DD (required, strict ISO)",
                   "instrument": "equity|non_equity|all",
                   "certified_only": "true|false",
                   "limit": "int?", "generation": "string?"},
        "response": {"as_of": "date", "member_count": "int",
                     "members": ["object(symbol,security_id,"
                                 "instrument_class,lifecycle_class,"
                                 "tier,dimensions,membership_basis)"],
                     "admitted_records": 0}},
    "GET /v1/calendar": {
        "summary": "Certified trading calendar; certified=true only for "
                   "verified_* statuses; strict ISO from/to, reversed "
                   "ranges -> 400; missing sessions never assumed "
                   "holidays",
        "params": {"from": "YYYY-MM-DD?", "to": "YYYY-MM-DD?",
                   "status": "prefix?", "generation": "string?"},
        "response": {"sessions": ["object(date,status,certified,"
                                  "source_id,evidence_uri,"
                                  "raw_evidence_sha256)"],
                     "count": "int", "admitted_records": 0}},
    "GET /v1/master/generation": {
        "summary": "Loaded security-master generation identity, bound "
                   "artifact hashes, restriction-evidence completeness "
                   "and identity anomalies",
        "params": {},
        "response": {"generation": "string",
                     "artifact_set_sha256": "sha256",
                     "master_csv_sha256": "sha256",
                     "master_rows": "int",
                     "calendar_sha256": "sha256|null",
                     "g13_sha256": "sha256|null",
                     "restriction_evidence_complete": "bool",
                     "identity_anomalies": "array",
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
                     "version": "1.1.0",
                     "description": "Read-only research security-master "
                                    "API with artifact integrity, "
                                    "identity-conflict rejection and "
                                    "separated PIT dimensions. "
                                    "admitted_records=0."},
            "paths": paths}
