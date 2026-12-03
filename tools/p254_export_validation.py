"""P254 export validation — checks contract compliance."""
import csv, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"

def validate_record(r):
    required = ["security_id", "symbol", "trade_date", "open", "high",
                "low", "close", "volume", "ca_adjustment_status",
                "source_lineage", "evidence_ref", "research_eligibility",
                "temporal_validity"]
    missing = [f for f in required if not r.get(f)]
    if missing:
        return "REJECT", missing
    if r["research_eligibility"] in ("HOLD_SOURCE_CONFLICT",
                                     "REJECT_STRUCTURAL_FAILURE"):
        return "REJECT", ["eligibility:" + r["research_eligibility"]]
    if r["research_eligibility"].startswith("HOLD_"):
        return "HOLD", [r["research_eligibility"]]
    return "PASS", []

def main():
    # validate p253 eligibility sample
    p = EV / "p253_research_eligibility.csv"
    if not p.exists():
        print("no eligibility file"); return 1
    counts = {"PASS": 0, "HOLD": 0, "REJECT": 0}
    for r in csv.DictReader(open(p, newline="", encoding="utf-8-sig")):
        status, reasons = validate_record(r)
        counts[status] += 1
    print(json.dumps(counts))
    return 0
if __name__ == "__main__":
    sys.exit(main())
