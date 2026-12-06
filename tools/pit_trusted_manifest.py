"""Externally pinned producer and independent review attestations.

The trust registry digest MUST be provisioned independently of the submitted
bundle. A caller deriving it from candidate bytes defeats authentication.
No production admission is performed here.
"""
import re
from tools.pit_evidence_candidates import canonical, digest, load_bound, aware, SHA, KEYS

COMMIT = re.compile(r"[0-9a-f]{40}")
PLACEHOLDERS = {"UNKNOWN", "NONE", "NULL", "N/A", "UNVERIFIED"}

def identity(value):
    if not isinstance(value, str) or not value.strip() or value != value.strip() or value.upper() in PLACEHOLDERS:
        raise ValueError("invalid_identity")
    return value

def authenticate(manifest_bytes, review_bytes, document_bytes, record,
                 registry_bytes, trusted_registry_sha, cutoff, *, authorization_at=None):
    """Verify exact externally approved bytes, not self-declared digests."""
    try:
        if not registry_bytes or not trusted_registry_sha:
            raise ValueError("missing_trust_registry")
        registry = load_bound(registry_bytes, trusted_registry_sha)
        if registry["schema"] != "nepse-pit-trust-registry/1":
            raise ValueError("trust_schema")
        mh, rh = digest(manifest_bytes), digest(review_bytes)
        matches = [x for x in registry["approved_pairs"]
                   if x["manifest_sha256"] == mh and x["review_sha256"] == rh]
        if len(matches) != 1:
            raise ValueError("untrusted_attestation_pair")
        pin = matches[0]
        m, review = load_bound(manifest_bytes, mh), load_bound(review_bytes, rh)
        if m["schema"] != "nepse-pit-producer/1" or review["schema"] != "nepse-pit-attestation/1":
            raise ValueError("attestation_schema")
        producer, reviewer, source = map(identity, (m["producer"], review["reviewer"], m["source_identity"]))
        if len({producer.casefold(), reviewer.casefold(), source.casefold()}) != 3:
            raise ValueError("self_attestation")
        for name, value in (("producer", producer), ("reviewer", reviewer), ("source_identity", source)):
            if pin[name] != value:
                raise ValueError("unauthorized_identity")
        if authorization_at is None:
            raise ValueError("missing_authorization_time")
        auth_time = aware(authorization_at)
        reviewed = aware(review["reviewed_at"])
        valid_from, valid_until = aware(pin["valid_from"]), aware(pin["valid_until"])
        if not valid_from <= reviewed <= auth_time < valid_until:
            raise ValueError("review_authorization_expired_or_not_yet_valid")
        if not COMMIT.fullmatch(m["source_commit"]):
            raise ValueError("invalid_source_commit")
        if not isinstance(document_bytes, bytes) or not document_bytes:
            raise ValueError("missing_document")
        if m["document_sha256"] != digest(document_bytes):
            raise ValueError("document_digest")
        if review["manifest_sha256"] != mh or review["decision"] != "VERIFIED_SOURCE_EXTRACTION":
            raise ValueError("review_binding")
        if m["record_sha256"] != digest(canonical(record)) or m["key"] != [record[k] for k in KEYS]:
            raise ValueError("record_binding")
        if any(m[k] != record[k] for k in ("release_id", "generation_id")):
            raise ValueError("generation_binding")
        fields = m["extracted_fields"]
        if not isinstance(fields, dict) or not fields or any(k not in record or canonical(record[k]) != canonical(v) for k,v in fields.items()):
            raise ValueError("extraction_binding")
        required = {"published_at", "evidence_available_at", "retrieved_at", "revision_published_at", "price_basis"}
        if not required <= fields.keys():
            raise ValueError("missing_extracted_fields")
        if record["price_basis"] != "RAW_UNADJUSTED":
            raise ValueError("adjusted_price")
        pub, rev, avail, ret = (aware(record[k]) for k in ("published_at","revision_published_at","evidence_available_at","retrieved_at"))
        if not pub <= rev <= avail <= ret <= aware(cutoff):
            raise ValueError("chronology")
        if aware(review["reviewed_at"]) < ret:
            raise ValueError("review_chronology")
        return {"status":"AUTHENTICATED_REVIEW_ONLY","manifest_sha256":mh,"review_sha256":rh,"record_sha256":m["record_sha256"],"admitted_records":0}
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        return {"status":"RESTRICTED","reason":str(exc),"admitted_records":0}


def certification_review(record, source_bytes, candidate_manifest, candidate_pin,
                         producer_manifest, independent_review, registry_bytes,
                         registry_pin, cutoff, release_id, generation_id, *, authorization_at=None):
    """Compose legacy PIT and independently pinned source checks; never admit."""
    from tools.pit_evidence_candidates import validate
    result = validate(record, source_bytes, candidate_manifest, candidate_pin,
                      cutoff, release_id, generation_id)
    if result["status"] != "PIT_REVIEW_CANDIDATE":
        return {"status":"RESTRICTED","reason":"candidate_gate_failed","admitted_records":0}
    auth = authenticate(producer_manifest, independent_review, source_bytes,
                        record, registry_bytes, registry_pin, cutoff, authorization_at=authorization_at)
    if auth["status"] != "AUTHENTICATED_REVIEW_ONLY":
        return auth
    return {**auth, "certification_eligible":False, "backtest_eligible":False,
            "production_release":"HOLD", "reason":"independent_release_acceptance_required"}
