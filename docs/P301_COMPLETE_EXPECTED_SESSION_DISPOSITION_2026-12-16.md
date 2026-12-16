# P301 complete expected-session disposition ledger

Generated from pinned chronology evidence at source commit `64df8c6f5dc46e1542509661175e93cbd574ea3e`.

| Measure | Count |
|---|---:|
| Expected sessions | 3,576 |
| Tested expected sessions with P296 output | 2,635 |
| Missing reconstruction output | 941 |
| Extra reconstruction dates (separate ledger) | 9 |
| Duplicate expected dates | 0 |

The date-set equation is `(2,644 P296 output dates - 9 P297 extras) + 941 P301 missing dates = 3,576`. The nine extras are retained in a separate ledger and excluded from the expected-session denominator.

The 2,635 tested rows retain their P306 chronology classification and point to P296 outputs pinned by the source commit. The 941 missing rows preserve the P301 source-path references. Those staging paths are reference-only and were not re-hashed in this GitHub-only pass. Missing reconstruction output is not evidence of zero trades or a closed session.

This artifact completes the date-denominator reconciliation only. It does not independently recertify the exchange calendar, resolve chronology, approve corrections, or admit data. `admitted_records=0`; production activation remains disabled.
