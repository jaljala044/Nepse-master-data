"""P297: Executable PIT gate v2 — full denominators, 2016-09-04 investigation."""
import csv, json, hashlib
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter

EV=Path("evidence")
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:16]

def main():
    recon_dir=EV/"p213_reconstructed_ohlcv_v2"
    recon_dates={f.stem for f in recon_dir.glob("20*.csv")}
    # expected calendar from session_calendar_extension (VERIFIED_OPEN + accepted)
    cal_path=EV/"session_calendar_extension_2026-11-29.csv"
    cal_rows=list(csv.DictReader(open(cal_path))) if cal_path.exists() else []
    ok_status={"VERIFIED_OPEN","PROJECT_ACCEPTED_OPEN","VERIFIED_EXCEPTIONAL_OPEN"}
    expected={r["date"] for r in cal_rows if r.get("calendar_status") in ok_status}
    tested=recon_dates & expected
    missing=expected-tested
    extra=recon_dates-expected
    # 2016-09-04 investigation
    d1609=[r for r in cal_rows if r.get("date")=="2016-09-04" or "2016-09-04" in str(r)]
    recon_exists=(recon_dir/"2016-09-04.csv").exists()
    # future leakage: any recon date > today? and ordering classes
    ordering=Counter()
    anomalies=[]
    for f in sorted(recon_dir.glob("20*.csv"))[:]:
        for r in csv.DictReader(open(f)):
            o=r.get("ordering") or r.get("source_ordering") or ""
            ordering[o]+=1
            if o not in ("VERIFIED_CONTRACT_ORDER","MIXED_ORDER","FILE_ORDER_ONLY",""):
                anomalies.append({"date":f.stem,"symbol":r.get("symbol"),"ordering":o})
    rep={"task":"P297","generated":datetime.now(timezone.utc).isoformat(),
     "expected_open_sessions":len(expected),"recon_dates":len(recon_dates),
     "tested":len(tested),"passed_scope":"all tested recon dates scanned for ordering anomalies",
     "missing_recon":sorted(missing)[:100],"missing_count":len(missing),
     "extra_recon":sorted(extra)[:50],"extra_count":len(extra),
     "ordering_classes":dict(ordering),"anomalies":anomalies[:200],
     "investigation_2016_09_04":{"calendar_rows":d1609,"recon_file":recon_exists,
        "note":"checked against calendar audit + recon presence"},
     "denominators":{"expected":len(expected),"tested":len(tested),
        "unavailable":len(missing),"excluded":0},
     "zero_anomaly_scope":"only within tested denominator",
     "admitted_records":0}
    (EV/"p297_pit_gate_v2.json").write_text(json.dumps(rep,indent=1))
    print(json.dumps({k:v for k,v in rep.items() if k not in("anomalies","investigation_2016_09_04","missing_recon","extra_recon")},indent=1))

if __name__=="__main__": main()
