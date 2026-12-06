"""Server-owned trust policy for review-only PIT certification.

The deployment administrator must mount a protected policy file and registry
directory. Neither may be writable by the request handler or evidence producer.
The active policy is reloaded per request; no positive authorization cache.
The minimum version and revoked history must survive deployment restarts.
"""
import os
from pathlib import Path
from datetime import datetime, timezone
from tools.pit_evidence_candidates import digest, load_bound, aware, SHA
from tools.pit_trusted_manifest import authenticate, certification_review

def _active_registry():
    path = os.environ.get("NEPSE_PIT_TRUST_POLICY")
    if not path:
        raise ValueError("missing_trust_registry")
    raw = Path(path).read_bytes()
    # This is a privileged deployment configuration, not a request input.
    policy = load_bound(raw, digest(raw))
    if policy["schema"] != "nepse-pit-active-policy/1":
        raise ValueError("policy_schema")
    version = policy["active_version"]
    floor = policy["minimum_version"]
    if type(version) is not int or type(floor) is not int or floor < 1 or version < floor:
        raise ValueError("registry_rollback")
    pin = policy["active_sha256"]
    if not isinstance(pin, str) or not SHA.fullmatch(pin):
        raise ValueError("invalid_active_pin")
    if version in policy["revoked_versions"] or pin in policy["revoked_digests"]:
        raise ValueError("registry_revoked")
    registry_bytes = (Path(path).parent / ("registry-" + pin + ".json")).read_bytes()
    registry = load_bound(registry_bytes, pin)
    if registry["schema"] != "nepse-pit-trust-registry/1" or registry["version"] != version:
        raise ValueError("registry_version_mismatch")
    now = datetime.now(timezone.utc)
    if not aware(registry["valid_from"]) <= now < aware(registry["valid_until"]):
        raise ValueError("registry_window")
    return registry_bytes, pin, version, policy

def _restricted(reason):
    return {"status":"RESTRICTED","reason":reason,"certification_eligible":False,
            "backtest_eligible":False,"admitted_records":0,"production_release":"HOLD"}

def review_for_consumer(record, source_bytes, candidate_manifest, candidate_pin,
                        producer_manifest, independent_review, cutoff, release_id,
                        generation_id):
    """Consumer adapter: request cannot pass registry, trust anchor or clock."""
    try:
        raw, pin, version, policy = _active_registry()
        reviewer = load_bound(independent_review, digest(independent_review))["reviewer"]
        if not isinstance(reviewer, str):
            raise ValueError("invalid_reviewer")
        if reviewer.casefold() in {x.casefold() for x in policy["revoked_reviewers"]}:
            raise ValueError("reviewer_revoked")
        if digest(independent_review) in policy["revoked_review_digests"]:
            raise ValueError("review_authorization_revoked")
        result = certification_review(record, source_bytes, candidate_manifest,
            candidate_pin, producer_manifest, independent_review, raw, pin,
            cutoff, release_id, generation_id)
        # Detect rotation/revocation during evaluation, including unchanged registry pins.
        raw2, pin2, version2, policy2 = _active_registry()
        if (pin, version, policy) != (pin2, version2, policy2):
            raise ValueError("trust_policy_changed")
        return {**result, "active_registry_sha256":pin,"active_registry_version":version,
                "certification_eligible":False,"backtest_eligible":False,
                "admitted_records":0,"production_release":"HOLD"}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        return _restricted(str(exc) if not isinstance(exc, OSError) else "trust_registry_unavailable")
