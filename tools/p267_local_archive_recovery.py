#!/usr/bin/env python3
"""Validate P267's committed evidence ledger; does not touch raw archives."""
import csv, json
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
EVID=ROOT/"evidence"
EXPECTED={"2015-06-01","2016-02-21","2016-04-05","2016-08-08","2016-08-09","2016-08-10","2016-11-30","2015-02-18","2015-02-26","2015-05-25","2015-07-26","2015-12-06","2015-12-27"}
ALLOWED={"RECOVERED","PARTIAL","NOT_FOUND","CALENDAR_CONFLICT","NO_TRADE_SUPPORTED","QUARANTINE"}
def validate():
 d=json.loads((EVID/"p267_local_archive_candidates_2015_2016.json").read_text())
 rows=d["dates"]
 assert len(rows)==13 and {x["trade_date"] for x in rows}==EXPECTED
 assert all(x["disposition"] in ALLOWED for x in rows)
 assert sum(x["disposition"]=="PARTIAL" for x in rows)==6
 assert sum(x["disposition"]=="NOT_FOUND" for x in rows)==7
 assert d["totals"]["admitted_records"]==0 and d["constraints"]["canonical_records_admitted"]==0
 with (EVID/"p267_local_archive_candidates_2015_2016.csv").open(newline="") as f: cr=list(csv.DictReader(f))
 assert len(cr)==13 and {x["trade_date"] for x in cr}==EXPECTED
 for x in rows:
  if x["disposition"]=="PARTIAL":
   p=next(y for y in d["p213_reconstruction"] if y["date"]==x["trade_date"])
   assert x["manifest_rows"]==p["transaction_rows"]
 return {"dates":13,"partial":6,"not_found":7,"admitted_records":0}
if __name__=="__main__": print(json.dumps(validate(),sort_keys=True))
