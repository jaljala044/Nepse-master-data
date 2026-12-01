"""P234 deterministic end-to-end historical pipeline.

Runs P206-P233 stages in dependency order with per-stage status.
Usage: python3 tools/p234_historical_pipeline.py [--stage P225]
"""
import json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
STAGES = [
    ("P206", "tools/p206_220_master_reconstruction.py"),
    ("P221", "tools/p221_224_repairs.py"),
    ("P223", "tools/p221_224_repairs.py"),
    ("P225", "tools/p225_reconstruct_ohlcv.py"),
    ("P226", "tools/p226_235_repairs.py"),
]
def main():
    stage = sys.argv[sys.argv.index("--stage")+1] if "--stage" in sys.argv else None
    results = {}
    for name, script in STAGES:
        if stage and name != stage:
            continue
        r = subprocess.run([sys.executable, str(ROOT/script)],
                           capture_output=True, text=True, cwd=ROOT)
        results[name] = {"exit": r.returncode,
                         "stdout_tail": r.stdout[-500:],
                         "status": "COMPLETE" if r.returncode == 0
                                   else "FAILED"}
    print(json.dumps(results, indent=1))
if __name__ == "__main__":
    main()
