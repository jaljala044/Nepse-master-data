import sys, json
sys.path.insert(0,'.')
import agent6_floorsheet_ohlcv_recovery as rec
import pandas as pd
from pathlib import Path
gap=json.loads(open('../evidence/agent6_gap_separation_2026-12-03.json').read())
dates=gap['counts']['missing_ohlcv_dates']
loaders={"chukul":rec.load_chukul,"hf":rec.load_hf,"kaggle":rec.load_kaggle}
out={}
for d in dates:
    for name,fn in loaders.items():
        df,sha=fn(d)
        if isinstance(df,str):
            out[f"{d}|{name}"]={"sha256":sha,"status":"CORRUPT"}; continue
        if df is None:
            out[f"{d}|{name}"]={"sha256":None,"status":"ABSENT"}; continue
        out[f"{d}|{name}"]={"sha256":sha,"status":"OK" if not df.empty else "EMPTY",
                            "txn_rows":int(len(df)),"symbols":int(df.symbol.nunique()) if len(df) else 0}
json.dump({"artifact":"agent6_ohlcv_v2_source_bindings","generated":"2026-12-03",
 "note":"per-(date,source) raw payload sha256 + row counts; chukul timestamps n/a (bydate files); historydata bar ts->trading_date = UTC+1 NPT rule",
 "bindings":out},open('../evidence/agent6_ohlcv_v2_source_bindings_2026-12-03.json','w'),indent=1)
print('done',len(out))
