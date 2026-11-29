# NEPSE Historical Validation — Consolidated Report

Generated: 2026-11-29T20:33:42.996871Z
Baseline open sessions 2011-01-01..2026-11-27: **3636** (prompt claimed 3630; discrepancy +6).
Archive inventory dates: 3401 (2401 with floorsheet path, 1000 missing).

## Classification counts

| classification | sessions |
|---|---:|
| CONFLICT | 1 |
| EXCHANGE_VERIFIED_OPEN | 228 |
| MULTI_SOURCE_VERIFIED_OPEN_CANDIDATE | 3400 |
| SINGLE_SOURCE_OPEN | 5 |
| VERIFIED_EXCEPTIONAL_OPEN | 2 |

## Annual coverage

| year | required | files located | files validated | proves trading | valid contracts | official summary | multi-source | exchange | single | closed | conflict | unknown | missing archive | verified open | pct |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2011 | 230 | 0 | 0 | 0 | 0 | 0 | 225 | 0 | 5 | 0 | 0 | 0 | 223 | 229 | 97.83 |
| 2012 | 230 | 0 | 0 | 0 | 0 | 0 | 230 | 0 | 0 | 0 | 0 | 0 | 230 | 230 | 100.0 |
| 2013 | 230 | 0 | 0 | 0 | 0 | 0 | 230 | 0 | 0 | 0 | 0 | 0 | 230 | 230 | 100.0 |
| 2014 | 227 | 0 | 0 | 0 | 0 | 0 | 227 | 0 | 0 | 0 | 0 | 0 | 227 | 227 | 100.0 |
| 2015 | 217 | 217 | 0 | 0 | 0 | 0 | 217 | 0 | 0 | 0 | 0 | 0 | 0 | 217 | 100.0 |
| 2016 | 231 | 232 | 0 | 0 | 0 | 0 | 231 | 0 | 0 | 0 | 0 | 0 | 0 | 231 | 100.0 |
| 2017 | 230 | 230 | 0 | 0 | 0 | 0 | 230 | 0 | 0 | 0 | 0 | 0 | 0 | 230 | 100.0 |
| 2018 | 240 | 240 | 0 | 0 | 0 | 0 | 240 | 0 | 0 | 0 | 0 | 0 | 0 | 240 | 100.0 |
| 2019 | 245 | 244 | 0 | 0 | 0 | 0 | 245 | 0 | 0 | 0 | 0 | 0 | 1 | 245 | 100.0 |
| 2020 | 184 | 173 | 0 | 0 | 0 | 0 | 182 | 0 | 0 | 0 | 0 | 0 | 11 | 182 | 98.91 |
| 2021 | 239 | 235 | 0 | 0 | 0 | 0 | 239 | 0 | 0 | 0 | 0 | 0 | 4 | 239 | 100.0 |
| 2022 | 242 | 242 | 0 | 0 | 0 | 0 | 242 | 0 | 0 | 0 | 0 | 0 | 0 | 242 | 100.0 |
| 2023 | 227 | 223 | 0 | 0 | 0 | 0 | 227 | 0 | 0 | 0 | 0 | 0 | 4 | 227 | 100.0 |
| 2024 | 232 | 168 | 0 | 0 | 0 | 0 | 232 | 0 | 0 | 0 | 0 | 0 | 64 | 232 | 100.0 |
| 2025 | 225 | 197 | 0 | 0 | 0 | 22 | 203 | 21 | 0 | 0 | 1 | 0 | 6 | 225 | 99.56 |
| 2026 | 207 | 0 | 0 | 0 | 0 | 207 | 0 | 207 | 0 | 0 | 0 | 0 | 0 | 207 | 100.0 |

## Blockers

- 2011: pre-2014-05 floorsheet SOURCE_UNAVAILABLE electronically; OHLCV/index evidence only; 223 archive dates lack rajeevpaudel floorsheet path
- 2012: pre-2014-05 floorsheet SOURCE_UNAVAILABLE electronically; OHLCV/index evidence only; 230 archive dates lack rajeevpaudel floorsheet path
- 2013: pre-2014-05 floorsheet SOURCE_UNAVAILABLE electronically; OHLCV/index evidence only; 230 archive dates lack rajeevpaudel floorsheet path
- 2014: pre-2014-05 floorsheet SOURCE_UNAVAILABLE electronically; OHLCV/index evidence only; 227 archive dates lack rajeevpaudel floorsheet path
- 2019: 1 archive dates lack rajeevpaudel floorsheet path
- 2020: 11 archive dates lack rajeevpaudel floorsheet path
- 2021: 4 archive dates lack rajeevpaudel floorsheet path
- 2023: 4 archive dates lack rajeevpaudel floorsheet path
- 2024: 64 archive dates lack rajeevpaudel floorsheet path
- 2025: 6 archive dates lack rajeevpaudel floorsheet path; session conflicts require official adjudication

## Notes

- floorsheet_file_validation.csv is produced incrementally; rerun tools/build_historical_session_register.py after tools/validate_rajeevpaudel_floorsheet.py finishes for final counts.
- Raw official NEPSE HTTP responses still require authorized capture; browser observations are extracted evidence pending independent review.
- Pre-2014-05 floorsheet remains SOURCE_UNAVAILABLE electronically; 2011-2014 sessions are adjudicated on OHLCV/index evidence only.
