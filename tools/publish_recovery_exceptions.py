"""Derive review-only exception registers from the original producer CSV."""
import csv
import hashlib
import json
import sys
from pathlib import Path

SOURCE = "b962f03d6c575132bab9c0712d4351c9d0cd57e051d1921216716e4ee932b061"
EXPECTED = {
    "identity_exceptions.csv": (3623,"270dacc7a363793504ec28af88a32ea0f709be6323cdc773a08fe4616d8636f7"),
    "calendar_exceptions.csv": (320,"7820607f4268072ccc723f9a1aac233319c91615a3451be3c57129bd7dd7b85b"),
}
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def derive(source, output):
    if sha(source)!=SOURCE:
        raise ValueError("Original producer CSV digest mismatch")
    output.mkdir(exist_ok=False)
    counts=dict.fromkeys(EXPECTED,0)
    with source.open(newline="",encoding="utf-8") as f:
        reader=csv.DictReader(f)
        import contextlib
        with contextlib.ExitStack() as stack:
            writers={n:csv.DictWriter(stack.enter_context((output/n).open("x",newline="",encoding="utf-8")),fieldnames=reader.fieldnames) for n in EXPECTED}
            for w in writers.values(): w.writeheader()
            for r in reader:
                if r["action"]!="HOLD" or r["eligible"]!="false" or r["publication_authentication"]!="UNVERIFIED":
                    raise ValueError("Unexpected admission state")
                for n,include in (("identity_exceptions.csv",r["identity_review"]=="UNRESOLVED_OR_CONFLICT"),("calendar_exceptions.csv",r["session_status"] in {"absent_from_calendar","verified_exceptional_open"})):
                    if include:
                        writers[n].writerow(r)
                        counts[n]+=1
    for n,(count,digest) in EXPECTED.items():
        if counts[n]!=count or sha(output/n)!=digest:
            raise ValueError("Register differs from preserved reference: "+n)
    (output/"manifest.json").write_text(json.dumps({"producer_artifact":16026473973,"producer_csv_sha256":SOURCE,"registers":{n:{"rows":v[0],"sha256":v[1]} for n,v in EXPECTED.items()},"admitted_records":0,"production":"HOLD"},sort_keys=True,indent=2)+"\n")
if __name__=="__main__":
    derive(Path(sys.argv[1]),Path(sys.argv[2]))
