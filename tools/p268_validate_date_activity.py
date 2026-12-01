#!/usr/bin/env python3
"""Validate P268 date-activity evidence; no source data is mutated."""
import csv, json
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
EVID=ROOT/"evidence"
DATES={"2015-06-01","2016-02-21","2016-04-05","2016-08-08","2016-08-09","2016-08-10","2016-11-30"}
def validate():
 d=json.loads((EVID/"p268_date_activity_crosscheck_2015_2016.json").read_text())
 rows=d["date_activity_rows"]
 assert len(rows)==24
 assert {x["date"] for x in rows}==DATES
 assert all(x["volume"]>0 for x in rows)
 assert sum(x["geometry"]=="VALID" for x in rows)==14
 assert sum(x["geometry"]=="INVALID" for x in rows)==10
 assert all(x["floorsheet_contract_evidence"] is False for x in rows)
 assert d["conclusions"]["raw_floorsheet_rows_recovered"]==0
 assert d["conclusions"]["six_p267_raw_files_rehashed"]==0
 assert d["conclusions"]["canonical_admission"]==0
 with (EVID/"p268_date_activity_crosscheck_2015_2016.csv").open(newline="") as f:
  c=list(csv.DictReader(f))
 assert len(c)==24 and {x["date"] for x in c}==DATES
 assert all(x["floorsheet_contract_evidence"].lower()=="false" for x in c)
 assert d["socrateai_2016_04_05"]["positive_volume_rows"]==66
 assert d["socrateai_2016_04_05"]["SKDBL_row_present"] is False
 return {"dates":7,"ohlcv_rows":24,"geometry_valid":14,"geometry_invalid":10,"raw_floorsheet_rows":0,"admitted_records":0}
if __name__=="__main__": print(json.dumps(validate(),sort_keys=True))
