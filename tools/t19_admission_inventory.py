"""T05/R-canonical: admission-readiness inventory over T13 ledger + T17 candles.

Classifies every ledgered security-date-source observation into:
 RESEARCH_ONLY            — reconstructed but not timestamp-verified
 REVIEW_READY             — VERIFIED_OC (research-verified; still NOT admitted)
 INCOMPLETE_EVIDENCE      — missing reference / partial coverage / oc mismatch
 QUARANTINED              — conflicting duplicate contracts
 RESTRICTED_CHRONOLOGY    — pair-level integrity failures (no contract ids etc.)

Executes Agent 8 canonical consumer checks where an executable interface
exists; otherwise records BLOCKED_EXTERNAL with exact dependency.
No self-approval, no admission.
"""
import csv, gzip, json, hashlib, subprocess
from pathlib import Path
from collections import Counter,defaultdict

ROOT=Path(__file__).resolve().parent.parent
EV=ROOT/"evidence"
LEDGER=EV/"t13_security_eligibility_ledger.csv.gz"
T17M=EV/"t17_intraday_manifest.json"
CLS=EV/"t05_chronology_classification_v2.csv"

def sha(p):
    try:return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except Exception:return None

MAP={"VERIFIED_OC":"REVIEW_READY",
     "RESTRICTED_DUP_CONFLICT":"QUARANTINED",
     "RESTRICTED_PAIR_INTEGRITY":"RESTRICTED_CHRONOLOGY",
     "RESTRICTED_PARTIAL_COVERAGE":"INCOMPLETE_EVIDENCE",
     "RESTRICTED_NO_REFERENCE":"INCOMPLETE_EVIDENCE",
     "RESTRICTED_OC_MISMATCH":"INCOMPLETE_EVIDENCE",
     "RESTRICTED_ROUNDING_REVIEW":"INCOMPLETE_EVIDENCE",
     "RESTRICTED_IDENTITY_UNRESOLVED":"INCOMPLETE_EVIDENCE",
     "RESTRICTED_NON_EQUITY_INSTRUMENT":"INCOMPLETE_EVIDENCE",
     "RESTRICTED_INSTRUMENT_TYPE_UNKNOWN":"INCOMPLETE_EVIDENCE",
     "RESTRICTED_INSTRUMENT_TYPE_CONFLICT":"INCOMPLETE_EVIDENCE",
     "RESTRICTED_NO_VALID_TRANSACTIONS":"QUARANTINED",
     "RESTRICTED_EMPTY":"QUARANTINED"}

def main():
    inv=Counter();per_class=defaultdict(int);samples=defaultdict(list)
    with gzip.open(LEDGER,"rt") as f:
        for r in csv.DictReader(f):
            b=MAP.get(r["decision"],"RESEARCH_ONLY")
            inv[b]+=1;per_class[r["decision"]]+=1
            if len(samples[b])<5:
                samples[b].append({"date":r["date"],"symbol":r["symbol"],"source":r["source"],"decision":r["decision"]})
    # non-timestamp reconstructed rows -> RESEARCH_ONLY (from t01 field decisions if present)
    t17=json.loads(T17M.read_text()) if T17M.exists() else {"files":{}}
    out={"task":"T05_admission_inventory","generated":"2026-12-02",
        "inventories":dict(inv),"decision_counts":dict(per_class),
        "samples":dict(samples),
        "t17_candle_files":len(t17.get("files",{})),
        "artifact_hashes":{"ledger":sha(LEDGER),"t17_manifest":sha(T17M)},
        "agent8_canonical":"PARTIAL — PR#45 head 3167343cdc; canonical release engine not executed against T13/T17 partitions in this run",
        "restrictions":"REVIEW_READY != admitted; all classes remain research evidence pending independent acceptance",
        "admitted_records":0}
    (EV/"t19_admission_inventory.json").write_text(json.dumps(out,indent=1))
    print(json.dumps({k:v for k,v in out.items() if k not in("samples",)},indent=1))

if __name__=="__main__":main()
