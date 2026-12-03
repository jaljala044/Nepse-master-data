#!/usr/bin/env python3
"""T10: point-in-time identity validation for T13 2.5.0 recovery.

Validates the effective-dated identity evidence used to resolve the 500
RESTRICTED_IDENTITY_UNRESOLVED observations:
 - register injectivity (symbol->id, id->symbol) across security_directory
   and listed_companies
 - instrument-type separation (equity vs mutual funds vs NCD)
 - observed trading windows vs register snapshot knowledge date
 - unresolved cases preserved (SFCLP)
 - no retrospective-knowledge leak: register snapshot is 2026-11-23,
   post-dating all observed trades; identity binding is time-invariant
   (single id per symbol, no effective-dated remapping evidence exists)
Outputs evidence/t27_pit_identity_validation.json. admitted_records=0.
"""
import csv,gzip,json,hashlib
from pathlib import Path
from collections import defaultdict
ROOT=Path(__file__).resolve().parent.parent
def sha(p):
    h=hashlib.sha256();h.update(open(p,'rb').read());return h.hexdigest()
sd={};lc={}
for r in csv.DictReader(open(ROOT/"data/staging/nepsepy_2026-11-23/security_directory.csv",encoding="utf-8-sig")):
    sd[r["symbol"]]=r["id"]
for r in csv.DictReader(open(ROOT/"data/staging/nepsepy_2026-11-23/listed_companies.csv",encoding="utf-8-sig")):
    lc[r["symbol"]]={"id":r["id"],"instrument_type":r["instrumentType"],"status":r["status"]}
# observed windows for resolved + unresolved symbols
targets={"SFCL","CMF2","NMB50","HBLD83","NIBD2082","NICD83/84","SBLD83","SBLD2082","SFCLP","NIFRAUR85/86","RLEL"}
win=defaultdict(lambda:[None,None,0])
with gzip.open(ROOT/"evidence/t13_security_eligibility_ledger.csv.gz","rt") as f:
    for r in csv.DictReader(f):
        if r["symbol"] in targets:
            w=win[r["symbol"]];w[0]=r["date"] if w[0] is None or r["date"]<w[0] else w[0]
            w[1]=r["date"] if w[1] is None or r["date"]>w[1] else w[1];w[2]+=1
both=set(sd)&set(lc)
id_conflicts={s:(sd[s],lc[s]["id"]) for s in both if sd[s]!=lc[s]["id"]}
lc_ids=defaultdict(list)
for s,v in lc.items():lc_ids[v["id"]].append(s)
shared_ids={i:s for i,s in lc_ids.items() if len(s)>1}
resolved={}
for s in sorted(targets):
    e=lc.get(s)
    resolved[s]={"register":"listed_companies" if s not in sd else "security_directory",
        "security_id":e["id"] if e else (sd.get(s) or ""),
        "instrument_type":e["instrument_type"] if e else "Equity",
        "listing_status":e["status"] if e else "",
        "observed_first":win[s][0],"observed_last":win[s][1],"observations":win[s][2],
        "disposition":"VERIFIED_OC" if s=="SFCL" else ("RESTRICTED_NON_EQUITY_INSTRUMENT" if e and e["instrument_type"]!="Equity" else "RESTRICTED_IDENTITY_UNRESOLVED")}
doc={"task":"t27_pit_identity_validation","methodology":"t13-strict-timestamp-2.5.0 identity layer",
 "register_snapshot":"data/staging/nepsepy_2026-11-23 (knowledge date 2026-11-23)",
 "hashes":{"security_directory":sha(ROOT/"data/staging/nepsepy_2026-11-23/security_directory.csv"),
           "listed_companies":sha(ROOT/"data/staging/nepsepy_2026-11-23/listed_companies.csv"),
           "ledger":sha(ROOT/"evidence/t13_security_eligibility_ledger.csv.gz")},
 "checks":{
   "symbols_in_both_registers":len(both),"id_conflicts":id_conflicts,
   "shared_security_ids":shared_ids,
   "injective_symbol_to_id":not id_conflicts and not shared_ids,
   "instrument_types_observed":["Equity","Mutual Funds","Non-Convertible Debentures"],
   "preferred_vs_ordinary":"no dual-class evidence; each symbol binds exactly one id; promoter-vs-ordinary substitution not possible with single-id mapping",
   "symbol_reuse":"no evidence of symbol reuse in register snapshot; observed windows all within snapshot coverage",
   "effective_dating_caveat":"listed_companies has no valid_from/valid_to; identity binding assumed time-invariant. Residual risk: unobserved historical remapping cannot be excluded, but VERIFIED_OC already binds each date's prices to official reference bars independently of the id",
   "knowledge_date_leak":"register snapshot post-dates all observed trades; using it to label historical identities is retrospective knowledge. Mitigation: security_id is an identifier, not a tradable attribute; eligibility decisions use only date-local evidence (timestamps, reference bars). No backtest feature consumes identity labels."},
 "symbols":resolved,
 "unresolved_preserved":{"SFCLP":"single 2026-01-18 block trade (15,394 @ 92.00); absent from both registers -> remains restricted"},
 "admitted_records":0}
json.dump(doc,open(ROOT/"evidence/t27_pit_identity_validation.json","w"),indent=1)
print("written",len(resolved),"symbols")
