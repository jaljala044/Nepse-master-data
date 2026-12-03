"""P234 deterministic end-to-end historical pipeline (repaired).

Runs P206-P243 stages in dependency order. Per-stage status is
COMPLETE only when required outputs exist AND subprocess exit==0.
Usage: python3 tools/p234_historical_pipeline.py [--stage PXXX]
"""
import json, subprocess, sys, hashlib
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"

STAGES = [
    ("P206", "tools/p206_220_master_reconstruction.py", "p206"),
    ("P207", "tools/p206_220_master_reconstruction.py", "p207"),
    ("P208", "tools/p206_220_master_reconstruction.py", "p208"),
    ("P209", "tools/p206_220_master_reconstruction.py", "p209"),
    ("P210", "tools/p206_220_master_reconstruction.py", "p210"),
    ("P211", "tools/p206_220_master_reconstruction.py", "p211"),
    ("P212", "tools/p206_220_master_reconstruction.py", "p212"),
    ("P213", "tools/p206_220_master_reconstruction.py", "p213"),
    ("P214", "tools/p206_220_master_reconstruction.py", "p214"),
    ("P215", "tools/p206_220_master_reconstruction.py", "p215"),
    ("P216", "tools/p206_220_master_reconstruction.py", "p216"),
    ("P217", "tools/p206_220_master_reconstruction.py", "p217"),
    ("P218", "tools/p206_220_master_reconstruction.py", "p218"),
    ("P219", "tools/p206_220_master_reconstruction.py", "p219"),
    ("P221", "tools/p221_224_repairs.py", "p221"),
    ("P222", "tools/p221_224_repairs.py", "p222"),
    ("P223", "tools/p221_224_repairs.py", "p223"),
    ("P224", "tools/p221_224_repairs.py", "p224"),
    ("P225", "tools/p236_239_reconstruct_v2.py", "p225v2"),
    ("P226", "tools/p226_235_repairs.py", "p226"),
    ("P227", "tools/p226_235_repairs.py", "p227"),
    ("P228", "tools/p226_235_repairs.py", "p228"),
    ("P229", "tools/p226_235_repairs.py", "p229"),
    ("P230", "tools/p226_235_repairs.py", "p230"),
    ("P231", "tools/p226_235_repairs.py", "p231"),
    ("P232", "tools/p226_235_repairs.py", "p232"),
    ("P233", "tools/p226_235_repairs.py", "p233"),
    ("P234", None, "self"),
]

def required_outputs(prefix):
    return [p.name for p in EV.glob(prefix + "_*")
            if p.suffix in (".json", ".csv")]

def main():
    only = sys.argv[sys.argv.index("--stage") + 1] \
        if "--stage" in sys.argv else None
    results = {}
    manifest = {"task": "P234", "stages": {}}
    for name, script, prefix in STAGES:
        if only and name != only:
            results[name] = {"status": "SKIPPED"}
            continue
        if script is None:
            results[name] = {"status": "SELF"}
            continue
        # skip if outputs already exist and fresh (idempotent)
        outs = required_outputs(prefix)
        before = {p: (EV / p).stat().st_mtime for p in outs}
        r = subprocess.run([sys.executable, str(ROOT / script)],
                           capture_output=True, text=True, cwd=ROOT,
                           timeout=7200)
        outs_after = required_outputs(prefix)
        new_or_changed = [p for p in outs_after
                          if p not in before or
                          (EV / p).stat().st_mtime != before.get(p)]
        ok = (r.returncode == 0 and bool(new_or_changed or outs_after))
        results[name] = {
            "status": "COMPLETE" if ok else "FAILED",
            "exit": r.returncode,
            "outputs": outs_after[:10],
            "stdout_tail": r.stdout[-300:],
            "stderr_tail": r.stderr[-300:],
        }
        manifest["stages"][name] = results[name]
        if r.returncode != 0:
            break  # fail-fast on first failure
    manifest["final"] = {"all_complete": all(
        v.get("status") == "COMPLETE" for v in results.values()
        if v.get("status") not in ("SKIPPED", "SELF")),
        "admitted_records": 0}
    (EV / "p234_pipeline_manifest.json").write_text(
        json.dumps(manifest, indent=1, default=str) + "\n")
    print(json.dumps(results, indent=1, default=str))

if __name__ == "__main__":
    main()
