"""Reviewed immutable version-chain selection; never admits records."""
from datetime import datetime, timezone
from tools.pit_evidence_candidates import aware, canonical, day, digest, load_bound, NEPAL, KEYS, SHA

def select(manifest_bytes, trusted_digest, artifacts, cutoff, release_id, generation_id, key):
    try:
        m=load_bound(manifest_bytes,trusted_digest)
        if m["schema"]!="nepse-pit-revision-chain/1":
            raise ValueError("schema")
        if not all(isinstance(x,str) and x.strip() and x.strip().upper() not in {"UNKNOWN","NONE","NULL","N/A","UNVERIFIED"} for x in (release_id,generation_id)):
            raise ValueError("identity")
        if (m["release_id"],m["generation_id"])!=(release_id,generation_id):
            raise ValueError("generation")
        if not isinstance(key,list) or len(key)!=3 or not all(isinstance(x,str) and x.strip() for x in key):
            raise ValueError("key")
        trade=day(key[2])
        cut=aware(cutoff)
        now=datetime.now(timezone.utc)
        if cut>now:
            raise ValueError("future_cutoff")
        if trade>cut.astimezone(NEPAL).date():
            raise ValueError("future_trade")
        session=m["sessions"][key[2]]
        close=aware(session["close_at"])
        if session["status"]!="VERIFIED_OPEN" or close.astimezone(NEPAL).date()!=trade:
            raise ValueError("session")
        chains=[x for x in m["chains"] if x["key"]==key]
        if len(chains)!=1 or not chains[0]["versions"]:
            raise ValueError("missing_or_ambiguous_chain")
        prev=prev_revision=prev_retrieval=original_pub=selected=None
        seen=set()
        for index,v in enumerate(chains[0]["versions"]):
            row=v["record"]
            h=digest(canonical(row))
            if h!=v["record_sha256"] or h in seen or v["previous_record_sha256"]!=prev:
                raise ValueError("record_hash_or_predecessor")
            seen.add(h)
            if [row[k] for k in KEYS]!=key or (row["release_id"],row["generation_id"])!=(release_id,generation_id):
                raise ValueError("record_identity")
            if row["price_basis"]!="RAW_UNADJUSTED":
                raise ValueError("unsupported_price_basis")
            sh,rh=v["source_sha256"],v["review_sha256"]
            for x in (sh,rh):
                if not isinstance(x,str) or not SHA.fullmatch(x) or digest(artifacts[x])!=x:
                    raise ValueError("artifact_hash")
            review=load_bound(artifacts[rh],rh)
            if (review["schema"]!="nepse-pit-independent-review/1" or review["record_sha256"]!=h or review["source_sha256"]!=sh or review["decision"]!="VERIFIED_CONTEMPORANEOUS_CAPTURE"):
                raise ValueError("review_binding")
            if not all(isinstance(review[k],str) and review[k].strip() and review[k].strip().upper() not in {"UNKNOWN","NONE","NULL","UNVERIFIED","N/A"} for k in ("reviewer","source_authority","source_reference","extraction_method")) or review["reviewer"].strip().casefold()==review["source_authority"].strip().casefold():
                raise ValueError("independent_review")
            pub,rev,avail,ret=(aware(row[k]) for k in ("published_at","revision_published_at","evidence_available_at","retrieved_at"))
            if not close<=pub<=rev<=avail<=ret<=aware(review["reviewed_at"])<=now:
                raise ValueError("chronology")
            if index==0:
                if row["revision_kind"]!="ORIGINAL" or pub!=rev:
                    raise ValueError("original_required")
                original_pub=pub
            elif row["revision_kind"]!="CORRECTION" or pub!=original_pub or rev<=prev_revision or ret<prev_retrieval:
                raise ValueError("revision_order")
            if ret<=cut:
                selected={"record":row,"record_sha256":h,"source_sha256":sh,"review_sha256":rh}
            prev,prev_revision,prev_retrieval=h,rev,ret
        if selected is None:
            return {"status":"HOLD","reason":"no_version_available_at_cutoff","admitted_records":0}
        return {"status":"PASS","scope":"PIT_REVIEW_CANDIDATE_ONLY","selected":selected,"manifest_sha256":trusted_digest,"decision_cutoff":cut.isoformat(),"admitted_records":0}
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError) as exc:
        return {"status":"REJECT","reason":str(exc),"admitted_records":0}
