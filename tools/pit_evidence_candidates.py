"""Research-only PIT candidate validation. No certification or admission mutation.

Trust boundary: manifest digest must come from independently reviewed evidence.
A matching hash proves byte identity, not the truth of a publication assertion.
Conservative policy: later retrieval never proves historical availability.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import io
import os
import tempfile
import json
import re
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

NEPAL = ZoneInfo("Asia/Kathmandu")
SHA = re.compile(r"[0-9a-f]{64}")
STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:[0-5]\d)")
KEYS = ("symbol", "security_id", "trade_date")
TIMES = ("published_at", "retrieved_at", "evidence_available_at", "revision_published_at")

def digest(data):
    return hashlib.sha256(data).hexdigest()

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()

def aware(value):
    if not isinstance(value,str) or not STAMP.fullmatch(value) or value.endswith("-00:00"):
        raise ValueError("ambiguous_timestamp")
    return datetime.fromisoformat(value.replace("Z","+00:00")).astimezone(timezone.utc)

def day(value):
    d=date.fromisoformat(value)
    if d.isoformat()!=value:
        raise ValueError("noncanonical_trade_date")
    return d

def load_bound(raw, expected):
    if not isinstance(expected,str) or not SHA.fullmatch(expected) or digest(raw)!=expected:
        raise ValueError("manifest_digest_mismatch")
    def unique(pairs):
        obj={}
        for k,v in pairs:
            if k in obj:
                raise ValueError("duplicate_json_key")
            obj[k]=v
        return obj
    try:
        result = json.loads(raw,object_pairs_hook=unique)
        # Bound nesting explicitly across Python decoder implementations.
        stack = [(result, 0)]
        while stack:
            node, depth = stack.pop()
            if depth > 64:
                raise ValueError("excessive_json_nesting")
            if isinstance(node, dict):
                stack.extend((value, depth + 1) for value in node.values())
            elif isinstance(node, list):
                stack.extend((value, depth + 1) for value in node)
        return result
    except RecursionError as exc:
        raise ValueError("excessive_json_nesting") from exc

def validate(record, source_bytes, manifest_bytes, trusted_digest, cutoff,
             release_id, generation_id):
    """Return candidate only, never a release-eligible row."""
    try:
        manifest=load_bound(manifest_bytes,trusted_digest)
        if manifest["schema"]!="nepse-pit-evidence/1":
            raise ValueError("unsupported_manifest_schema")
        invalid_id = {"UNKNOWN", "UNVERIFIED", "NONE", "NULL", "N/A"}
        if not all(isinstance(v, str) and v.strip() and v.strip().upper() not in invalid_id
                   for v in (release_id, generation_id)):
            raise ValueError("missing_generation_identity")
        for obj in (manifest,record):
            if (obj["release_id"],obj["generation_id"])!=(release_id,generation_id):
                raise ValueError("cross_generation")
        if not all(isinstance(record[k],str) and record[k].strip() for k in KEYS):
            raise ValueError("missing_record_key")
        trade=day(record["trade_date"])
        cut=aware(cutoff)
        if trade>cut.astimezone(NEPAL).date():
            raise ValueError("future_trade_date")
        key=[record[k] for k in KEYS]
        matches=[x for x in manifest["records"] if x["key"]==key]
        if len(matches)!=1:
            raise ValueError("missing_or_duplicate_record_binding")
        bound=matches[0]
        if digest(canonical(record))!=bound["record_sha256"]:
            raise ValueError("record_digest_mismatch")
        if digest(source_bytes)!=bound["source_sha256"]:
            raise ValueError("source_digest_mismatch")
        if bound["availability_basis"]!="CONTEMPORANEOUS_CAPTURE_REVIEWED":
            raise ValueError("historical_availability_unverified")
        if not isinstance(bound["review_evidence"],str) or not bound["review_evidence"].strip():
            raise ValueError("missing_review_evidence")
        session=manifest["sessions"][record["trade_date"]]
        if session["status"]!="VERIFIED_OPEN":
            raise ValueError("session_unverified")
        close=aware(session["close_at"])
        if close.astimezone(NEPAL).date()!=trade:
            raise ValueError("session_date_mismatch")
        pub,ret,avail,rev=(aware(record[k]) for k in TIMES)
        if not close<=pub<=rev<=avail<=ret<=cut:
            raise ValueError("chronology_or_cutoff_violation")
        if record["price_basis"]!="RAW_UNADJUSTED":
            raise ValueError("adjusted_or_other_basis_unsupported")
        if record["revision_kind"]!="ORIGINAL" or rev!=pub:
            raise ValueError("revision_requires_version_chain_review")
        return {"status":"PIT_REVIEW_CANDIDATE","reasons":[],"admitted_records":0,
                "manifest_sha256":trusted_digest,"record_sha256":bound["record_sha256"],
                "decision_cutoff":cut.isoformat(),"release_id":release_id,"generation_id":generation_id}
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError) as exc:
        return {"status":"RESTRICTED","reasons":[str(exc)],"admitted_records":0}

def unresolved_register(ledger_bytes, expected_sha, expected_rows):
    """Immutable ledger has no timestamp/provenance joins: do not invent them."""
    if digest(ledger_bytes)!=expected_sha:
        raise ValueError("ledger_digest_mismatch")
    reader=csv.DictReader(io.StringIO(ledger_bytes.decode("utf-8"),newline=""),strict=True)
    required=set(KEYS)|{"point_in_time","eligible"}
    if not reader.fieldnames or not required<=set(reader.fieldnames) or len(reader.fieldnames)!=len(set(reader.fieldnames)):
        raise ValueError("ledger_schema_mismatch")
    seen=set()
    counts=Counter()
    output=io.StringIO(newline="")
    writer=csv.writer(output,lineterminator="\n")
    writer.writerow([*KEYS,"pit_status","reason","source","published_at","retrieved_at","evidence_available_at","revision_published_at"])
    for row in reader:
        if None in row or any(v is None for v in row.values()):
            raise ValueError("malformed_ledger_row")
        key=tuple(row[k] for k in KEYS)
        if not all(key) or key in seen:
            raise ValueError("duplicate_or_empty_key")
        day(key[2])
        seen.add(key)
        if row["point_in_time"]!="UNVERIFIED" or row["eligible"]!="BLOCKED":
            raise ValueError("unexpected_ledger_status")
        counts[key[2][:4]]+=1
        writer.writerow([*key,"RESTRICTED","NO_AUTHENTICATED_TIMESTAMP_JOIN","UNKNOWN","","","",""])
    if len(seen)!=expected_rows:
        raise ValueError("ledger_count_mismatch")
    raw=output.getvalue().encode()
    return raw,{"schema":"nepse-pit-unresolved-register/1","ledger_sha256":expected_sha,
                "register_sha256":digest(raw),"records":len(seen),"restricted":len(seen),
                "pit_candidates":0,"admitted_records":0,"year_counts":dict(sorted(counts.items())),
                "source_attribution":"UNAVAILABLE_IN_LEDGER","production_release":"HOLD"}

def publish_register(raw, output):
    """Publish only complete bytes, without replacing any existing evidence.

    An atomic same-directory hard link is the no-clobber commit point. A failed
    writer may leave a .pending file after SIGKILL, but never a partial final
    register. Operators must inspect orphan .pending files, not auto-promote them.
    """
    output = Path(output)
    pending = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", dir=output.parent,
                                         prefix=f".{output.name}.",
                                         suffix=".pending", delete=False) as f:
            pending = Path(f.name)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.link(pending, output)  # Atomic no-overwrite publication.
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)
    fd = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def verify_existing_register(raw, output):
    """Recover an unacknowledged publish without changing existing evidence."""
    output = Path(output)
    if not output.is_file() or digest(output.read_bytes()) != digest(raw):
        raise ValueError("published_register_digest_mismatch")
    return True


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--ledger",type=Path,required=True)
    p.add_argument("--expected-sha",required=True)
    p.add_argument("--expected-rows",type=int,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--verify-existing",action="store_true",
                   help="Read-only verification after a lost publish acknowledgement")
    a=p.parse_args()
    raw,summary=unresolved_register(a.ledger.read_bytes(),a.expected_sha,a.expected_rows)
    if a.verify_existing:
        verify_existing_register(raw, a.output)
        summary = {**summary, "publication_status": "VERIFIED_EXISTING"}
    else:
        publish_register(raw, a.output)
    print(json.dumps(summary,sort_keys=True))

if __name__=="__main__":
    main()
