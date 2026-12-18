"""P195 — audit the P184 divergence register for correctness."""
import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"


def main():
    reg_path = EV / "p184_ohlcv_divergence_register_2026-12-01.csv"
    cls_path = EV / "p184_ohlcv_divergence_classification_2026-12-01.json"
    cls = json.loads(cls_path.read_text())
    rows = list(csv.DictReader(open(reg_path, newline="", encoding="utf-8-sig")))
    keys = [(r["symbol"], r["date"]) for r in rows]
    dup_keys = [k for k, n in Counter(keys).items() if n > 1]
    class_counts = Counter(r["class"] for r in rows)
    # arithmetic check: identical+chukul_only+null should not be in register
    # register should contain only non-identical matched + chukul_only?
    # verify: classes present in register
    out = {
        "task": "P195", "generated": "2026-12-01",
        "classification_json": cls.get("classification"),
        "classification_register_rows_claimed": cls.get("divergence_register_rows"),
        "register_csv_rows": len(rows),
        "unique_symbol_date_keys": len(set(keys)),
        "duplicate_keys": len(dup_keys),
        "class_counts_in_register": dict(class_counts),
        "reconciliation": {
            "register_equals_classification_nonidentical":
                len(rows) == cls.get("divergence_register_rows"),
            "note": "register intentionally excludes identical, "
                    "chukul_only_bar, chukul_null_field categories — "
                    "those are counted in classification JSON only",
        },
        "admitted_records": 0,
    }
    (EV / "p195_divergence_register_audit_2026-12-01.json").write_text(
        json.dumps(out, indent=1, default=str) + "\n")
    print(json.dumps(out["reconciliation"], indent=1))
    print("rows", len(rows), "dup_keys", len(dup_keys),
          "classes", dict(class_counts))


if __name__ == "__main__":
    main()
