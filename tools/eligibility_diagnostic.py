#!/usr/bin/env python3
"""Read-only, hash-bound record eligibility diagnostic."""
from __future__ import annotations
import argparse, csv, hashlib, json
from collections import Counter
from pathlib import Path

KEY=("symbol","security_id","trade_date")
LEDGER_SHA256="cb77dbfd4538314d587113b014db4a80fbce5992a01853b75b0f2f80c69b6f31"
OVERLAY_SHA256="4c5e84ecf74d097a578f6a1bd2c54c66a1f5eb6e39b7324db486395202809b9a"
GATES={
 "identity":("identity",{"VERIFIED"}),"lifecycle":("lifecycle",{"VERIFIED"}),
 "session":("session",{"VERIFIED"}),"source_bytes":("source_bytes",{"VERIFIED"}),
 "source_provenance":("source_provenance",{"VERIFIED"}),
 "price_basis":("price_basis",{"RAW_UNADJUSTED"}),
 "corporate_action":("ca_clearance",{"VERIFIED"}),
 "point_in_time":("point_in_time",{"VERIFIED"}),
 "admission_authority":("admission_authority",{"VERIFIED"}),
 "raw_price_eligible":("raw_price_eligible",{"VERIFIED"}),
 "raw_price_authenticated":("raw_price_authenticated",{"VERIFIED"}),
 "adjusted_series":("adjusted_series_eligible",{"VERIFIED"}),
 "turnover":("turnover_evidence",{"VERIFIED"}),
}
def sha256_file(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as f:
  for chunk in iter(lambda:f.read(1048576),b""): h.update(chunk)
 return h.hexdigest()
def read_csv(path):
 with Path(path).open("r",encoding="utf-8-sig",newline="") as f: return list(csv.DictReader(f))
def index_unique(rows,label):
 out={}
 for row in rows:
  key=tuple((row.get(k) or "").strip() for k in KEY)
  if not all(key): raise ValueError(f"{label}: empty join-key component: {key!r}")
  if key in out: raise ValueError(f"{label}: duplicate join key: {key!r}")
  out[key]=row
 return out
def verify_pin(path,expected,label):
 if not expected or len(expected)!=64: raise ValueError(f"{label}: explicit 64-character SHA-256 pin required")
 observed=sha256_file(path)
 if observed.lower()!=expected.lower(): raise ValueError(f"{label}: SHA-256 mismatch; expected={expected}, observed={observed}")
 return observed
def turnover_disposition(row):
 if row is None: return "OVERLAY_ROW_MISSING","No matching turnover overlay row"
 sources=[s for s in (row.get("floorsheet_sources") or "").split(";") if s]
 candidate=(row.get("floorsheet_candidate") or "").strip()
 if len(sources)>=2 and candidate: return "AVAILABLE_NOT_IMPORTED","At least two indexed floorsheet sources agree; candidate remains unadjudicated"
 if len(sources)>=2: return "SOURCE_CONFLICT","Multiple indexed floorsheet sources disagree"
 if len(sources)==1: return "PARTIALLY_AVAILABLE","Only one indexed floorsheet source; corroboration is insufficient"
 return "MISSING_ALL_ACCESSIBLE_SOURCES","No indexed floorsheet source is recorded"
def build_diagnostic(ledger_rows,overlay_rows,ca_rows,expected_ledger_rows=None):
 ledger=index_unique(ledger_rows,"ledger"); overlay=index_unique(overlay_rows,"turnover overlay"); ca=index_unique(ca_rows,"corporate-action mapping")
 if expected_ledger_rows is not None and len(ledger)!=expected_ledger_rows: raise ValueError(f"Unexpected ledger population: {len(ledger)} (expected {expected_ledger_rows})")
 if set(ca)!=set(ledger):
  raise ValueError(f"Corporate-action mapping is not a one-to-one ledger match: missing={len(set(ledger)-set(ca))}, extra={len(set(ca)-set(ledger))}")
 records=[]; blocker_counts=Counter(); cohorts=Counter(); before=Counter(); after=Counter()
 for key in sorted(ledger):
  l=ledger[key]; o=overlay.get(key); c=ca[key]; failures=[]; gate_values={}
  for gate,(field,accepted) in GATES.items():
   value=(l.get(field) or "").strip()
   if gate=="corporate_action":
    mapped=(c.get("ca_clearance") or "").strip()
    value=f"ledger:{value}|mapping:{mapped}"
    passed=(l.get(field) or "").strip() in accepted and mapped in accepted
   else: passed=value in accepted
   gate_values[gate]=value
   if not passed: failures.append(gate)
  turn_class,turn_detail=turnover_disposition(o)
  # Candidates remain blocked until a successor ledger records adjudicated turnover.
  if "turnover" not in failures: failures.append("turnover")
  ca_candidate=(c.get("ca_candidate_status") or "UNKNOWN").strip() or "MAPPING_STATUS_MISSING"
  original=(l.get("eligible") or "").strip(); before[original]+=1; after[original]+=1
  cohort="+".join(failures) if failures else "NO_RECORDED_BLOCKER"; cohorts[cohort]+=1
  for item in failures: blocker_counts[item]+=1
  records.append({
   "symbol":key[0],"security_id":key[1],"trade_date":key[2],
   "ledger_eligible_before":original,"ledger_eligible_after":original,
   "diagnostic_eligibility":"BLOCKED" if failures else "REVIEW_REQUIRED",
   "blocker_count":len(failures),"blockers":";".join(failures),"blocker_cohort":cohort,
   "turnover_disposition":turn_class,"turnover_sources":(o or {}).get("floorsheet_sources",""),
   "turnover_candidate":(o or {}).get("floorsheet_candidate",""),"turnover_detail":turn_detail,
   "ca_candidate_status":ca_candidate,"ca_mapping_clearance":c.get("ca_clearance",""),
   "point_in_time_status":l.get("point_in_time",""),"adjusted_series_status":l.get("adjusted_series_eligible",""),
   **{f"gate_{k}":v for k,v in gate_values.items()}})
 summary={
  "artifact":"read_only_hash_bound_eligibility_diagnostic","schema_version":1,
  "ledger_rows":len(records),"overlay_rows":len(overlay),"corporate_action_mapping_rows":len(ca),
  "ledger_eligibility_before":dict(sorted(before.items())),"ledger_eligibility_after":dict(sorted(after.items())),
  "admission_status_changed":False,"admitted_records_before":sum(v for k,v in before.items() if k != "BLOCKED"),"admitted_records_after":sum(v for k,v in after.items() if k != "BLOCKED"),
  "production":"HOLD","ai_buy":"DISABLED","blocker_record_counts":dict(sorted(blocker_counts.items())),
  "blocker_cohorts":[{"rank":i,"blocker_combination":name,"records":count} for i,(name,count) in enumerate(sorted(cohorts.items(),key=lambda x:(-x[1],x[0])),1)],
  "interpretation":{"AVAILABLE_NOT_IMPORTED":"evidence candidate only; not admitted",
   "NO_DETECTED_CA_EVENT_IN_WINDOW":"not proof of no corporate action and not clearance",
   "REVIEW_REQUIRED":"no blocker observed in supplied dimensions; independent qualification still required"}}
 return records,summary
def write_outputs(out_dir,records,summary,manifest):
 out=Path(out_dir); out.mkdir(parents=True,exist_ok=True)
 rp=out/"eligibility_record_diagnostic.csv"; fields=list(records[0])
 with rp.open("w",encoding="utf-8",newline="") as f:
  w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(records)
 cp=out/"eligibility_cohort_summary.csv"
 with cp.open("w",encoding="utf-8",newline="") as f:
  w=csv.DictWriter(f,fieldnames=["rank","blocker_combination","records"]); w.writeheader(); w.writerows(summary["blocker_cohorts"])
 summary["input_manifest"]=manifest
 sp=out/"eligibility_diagnostic_summary.json"; sp.write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf-8")
 return rp,cp,sp
def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument("--ledger",type=Path,required=True); p.add_argument("--turnover-overlay",type=Path,required=True)
 p.add_argument("--ca-mapping",type=Path,required=True); p.add_argument("--expected-ledger-sha256",default=LEDGER_SHA256)
 p.add_argument("--expected-overlay-sha256",default=OVERLAY_SHA256); p.add_argument("--expected-ca-mapping-sha256",required=True)
 p.add_argument("--out-dir",type=Path,required=True); a=p.parse_args()
 manifest={}
 for name,path,pin in (("ledger",a.ledger,a.expected_ledger_sha256),("turnover_overlay",a.turnover_overlay,a.expected_overlay_sha256),("corporate_action_mapping",a.ca_mapping,a.expected_ca_mapping_sha256)):
  manifest[name]={"path":str(path),"sha256":verify_pin(path,pin,name),"expected_sha256":pin}
 records,summary=build_diagnostic(read_csv(a.ledger),read_csv(a.turnover_overlay),read_csv(a.ca_mapping),expected_ledger_rows=211311)
 outputs=write_outputs(a.out_dir,records,summary,manifest)
 print(json.dumps({"ledger_rows":summary["ledger_rows"],"admitted_records_before":0,"admitted_records_after":0,"admission_status_changed":False,"outputs":[str(x) for x in outputs]},indent=2))
if __name__=="__main__": main()
