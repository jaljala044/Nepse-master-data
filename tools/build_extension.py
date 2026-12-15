"""Deterministic HOLD-only derived-history extension; never authenticates publication."""
import argparse
import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def read_snapshot(raw):
    with io.StringIO(raw.decode("utf-8-sig"), newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError("invalid CSV header")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError("invalid CSV row width")
            yield row

def read(path):
    yield from read_snapshot(Path(path).read_bytes())

def trade_date(row):
    values = {row[k] for k in ("trade_date", "trading_date", "date") if k in row and row[k]}
    if len(values) != 1:
        raise ValueError("missing or conflicting date aliases")
    value = values.pop()
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("noncanonical date")
    return value

def calendar_state(a, b):
    if len(set(a))>1 or len(set(b))>1 or (a and b and set(a)!=set(b)):
        return "CONFLICTING"
    if not a or not b:
        return "UNKNOWN"
    status=next(iter(a))
    if status in {"verified_closed","verified_exceptional_closed"}:
        return "CLOSED"
    if status in {"verified_open","verified_exceptional_open","project_accepted_open"}:
        return "OPEN_REPORTED"
    return "UNKNOWN"

def defects(row):
    out = []
    values = {}
    for field in ("open", "high", "low", "close", "volume"):
        raw = row.get(field, "")
        if not raw.strip():
            out.append((field, "MISSING"))
            continue
        try:
            v = Decimal(raw)
        except InvalidOperation:
            out.append((field, "MALFORMED"))
            continue
        if not v.is_finite():
            out.append((field, "NONFINITE"))
            continue
        values[field] = v
        if field == "volume":
            if v < 0:
                out.append((field, "NEGATIVE_VOLUME"))
            elif v == 0:
                out.append((field, "ZERO_VOLUME"))
        elif v <= 0:
            out.append((field, "NONPOSITIVE"))
    for a,b in (("low","high"),("low","open"),("low","close"),("open","high"),("close","high")):
        if a in values and b in values and values[a] > values[b]:
            out.append((a+":"+b,"GEOMETRY"))
    return out

def write(path, rows, fields):
    with path.open("x", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

def build(extension, original, master, calendar, baseline, provenance, output, pins,
          expected=159442, original_expected=211311, supporting=None):
    inputs = dict(extension=extension, original=original, master=master, calendar=calendar,
                  baseline=baseline, provenance=provenance)
    inputs.update(supporting or {})
    raw_inputs={k:Path(v).read_bytes() for k,v in inputs.items()}
    hashes = {k:hashlib.sha256(b).hexdigest() for k,b in raw_inputs.items()}
    if hashes != pins:
        raise ValueError("input SHA256 mismatch or missing pin")
    ext=list(read_snapshot(raw_inputs["extension"]))
    orig=list(read_snapshot(raw_inputs["original"]))
    if len(ext)!=expected or len(orig)!=original_expected:
        raise ValueError("population mismatch")
    prov=json.loads(raw_inputs["provenance"].decode("utf-8"))["symbols_detail"]
    if Counter(r["symbol"] for r in ext)!=Counter({s:v["bars"] for s,v in prov.items()}):
        raise ValueError("symbol population mismatch")
    identities=defaultdict(list)
    for r in read_snapshot(raw_inputs["master"]):
        start,end=r["effective_from"],r["effective_to"]
        for value in (start,end):
            if value and date.fromisoformat(value).isoformat()!=value:
                raise ValueError("noncanonical identity boundary")
        if start and end and start>end:
            raise ValueError("reversed identity interval")
        identities[r["symbol"]].append(r)
    def cal(raw):
        d=defaultdict(set)
        for r in read_snapshot(raw):
            d[r["date"]].add(r["status"])
        return d
    c1,c2=cal(raw_inputs["calendar"]),cal(raw_inputs["baseline"])
    def key(r):
        return (r.get("security_id",""),trade_date(r))
    old=Counter(key(r) for r in orig if r.get("security_id"))
    oldsym=Counter((r["symbol"],key(r)[1]) for r in orig)
    ledger=[]; exceptions=[]; cross=[]; ids=[]; calendars=[]; overlaps=[]; auth=[]
    keys=Counter()
    symbol_keys=Counter((r["symbol"],trade_date(r)) for r in ext)
    for i,r in enumerate(ext,1):
        symbol=r["symbol"]; day=trade_date(r)
        date.fromisoformat(day)
        candidates=[m for m in identities[symbol] if m["effective_from"] and m["effective_from"]<=day and (not m["effective_to"] or day<=m["effective_to"])]
        sidset={m["security_id"] for m in candidates if m["security_id"]}
        sid=next(iter(sidset)) if len(sidset)==1 else ""
        status="CANDIDATE" if sid else ("CONFLICTING" if len(sidset)>1 else "UNRESOLVED" if identities[symbol] else "MISSING")
        rowid=str(i)
        base=dict(observation_id=rowid,symbol=symbol,trading_date=day)
        ds=defects(r)
        for field,reason in ds:
            exceptions.append(dict(base,field=field,reason=reason,raw_value=r.get(field.split(":")[0],""),other_raw_value=r.get(field.split(":")[-1],"") if ":" in field else ""))
        numeric=any(reason not in {"GEOMETRY","ZERO_VOLUME"} and field!="volume" for field,reason in ds)
        geometry=any(reason=="GEOMETRY" for _,reason in ds)
        if ds:
            cross.append(dict(base,numeric_domain=str(numeric).lower(),geometry=str(geometry).lower(),volume_issue=str(any(field=="volume" for field,_ in ds)).lower(),historical_classification="UNAVAILABLE"))
        ids.append(dict(base,security_id=sid,identity_status=status,candidate_ids=";".join(sorted(sidset)),lifecycle=";".join(sorted({m.get("lifecycle_class","") for m in candidates})),suspension_status="UNVERIFIED"))
        a,b=sorted(c1[day]),sorted(c2[day])
        calendars.append(dict(base,calendar_status=";".join(a),baseline_status=";".join(b),agreement=calendar_state(a,b)))
        if sid: keys[(sid,day)]+=1
        overlaps.append(dict(base,security_id=sid,original_canonical_matches=str(old[(sid,day)]) if sid else "",original_symbol_matches=oldsym[(symbol,day)],extension_symbol_matches=symbol_keys[(symbol,day)]))
        auth.append(dict(base,declared_raw_sha256=prov[symbol]["sha256"],raw_source_status="RAW_SOURCE_UNAVAILABLE",publication_authentication="UNVERIFIED",published_at=""))
        ledger.append(dict(base,security_id=sid,identity_status=status,raw_row_json=json.dumps(r,sort_keys=True,ensure_ascii=False,separators=(",",":")),action="HOLD",eligible="false",raw_source_status="RAW_SOURCE_UNAVAILABLE",publication_authentication="UNVERIFIED"))
    for r in overlaps:
        r["extension_canonical_matches"]=str(keys[(r["security_id"],r["trading_date"])]) if r["security_id"] else ""
    output=Path(output); output.mkdir(parents=True,exist_ok=False)
    tables={
        "extension_certification_ledger.csv":ledger,
        "extension_exception_register.csv":exceptions,
        "exception_classification_crosswalk.csv":cross,
        "security_identity_reconciliation.csv":ids,
        "calendar_validation_register.csv":calendars,
        "canonical_overlap_register.csv":overlaps,
        "original_source_authentication_register.csv":auth}
    for name,rows in tables.items():
        fields=list(rows[0]) if rows else ["observation_id","symbol","trading_date"] + (["field","reason","raw_value","other_raw_value"] if name=="extension_exception_register.csv" else ["numeric_domain","geometry","volume_issue","historical_classification"])
        write(output/name,rows,fields)
    manifest=dict(input_sha256=hashes,extension_rows=len(ledger),original_rows=len(orig),affected_rows=len(cross),defect_occurrences=len(exceptions),admitted_records=0,production="HOLD",ai_buy="DISABLED",output_sha256={n:sha(output/n) for n in sorted(tables)})
    (output/"extension_manifest.json").write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n")
    (output/"SHA256SUMS.txt").write_text("".join(f"{sha(p)}  {p.name}\n" for p in sorted(output.iterdir())))
    return manifest

if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("extension","original","master","calendar","baseline","provenance","output","pins"):
        p.add_argument("--"+k,required=True)
    for k in ("identity_acceptance","calendar_certification","calendar_summary"):
        p.add_argument("--"+k,required=True)
    a=vars(p.parse_args())
    a["supporting"]={k:a.pop(k) for k in ("identity_acceptance","calendar_certification","calendar_summary")}
    a["pins"]=json.loads(Path(a["pins"]).read_text())
    print(json.dumps(build(**a),sort_keys=True))
