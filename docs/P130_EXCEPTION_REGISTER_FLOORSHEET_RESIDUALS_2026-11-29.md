# P130 — Exception-register floorsheet audit residuals (2026-11-29)

Follow-up to the `exception_register_floorsheet_audit` run over the 1,333
smc-data exception-register rows (tools/exception_register_floorsheet_audit.py,
evidence `exception_register_floorsheet_audit_2026-11-29.{csv,json}`).

## Verdict summary

| Verdict | Keys | Meaning |
|---|---|---|
| FLOORSHEET_HLCV_MATCH_OPEN_DIFFERS | 798 | H/L/C/V corroborated by primary floorsheet; open differs = the documented ATO prev-close-open defect |
| FLOORSHEET_CLOSE_ONLY_MATCH | 62 | Only close corroborated |
| FLOORSHEET_FULL_MATCH | 2 | All five fields match |
| FLOORSHEET_HL_MATCH_ONLY | 9 | H/L match; close/volume diverge — see below |
| FLOORSHEET_NO_FIELD_MATCH | 5 | Floorsheet contradicts the register row — see below |
| SYMBOL_ABSENT_FROM_FLOORSHEET | 7 | Symbol has no contracts that date in coverage |
| NO_FLOORSHEET_COVERAGE | 450 | Pre-2014-05-08 (archive start) — mostly 2009–2013 rows |

## Contradicted rows (floorsheet says register is wrong)

| Symbol | Date | Register OHLCV | Floorsheet H/L/VWAP(last)/Vol |
|---|---|---|---|
| AHPC | 2018-11-06 | 128/123/123/125, v136 | H126 L124, last 126, v136 — register H/L corrupted (known FAIL-72 session) |
| AHPC | 2019-09-19 | 102/99/100/99, v1363 | H102 L98, last 98, **v8258** — volume 6× undercount |
| API | 2018-11-06 | 176/179/176/181, v699 | H182 L179, last 180, v699 — register O/H/L shifted vs floorsheet |
| MERO | 2017-04-27 | 1206/1326/1230/1326, v312 | H1352 L1230, last 1352, v312 — register range truncated |
| MERO | 2017-05-22 | 2550/2805/2601/2805, v1780 | H2861 L2601, last 2861, v1780 — register range truncated |

The two 2018-11-06 rows are the already-documented FAIL-72 thin-session
corruption. The three others are new candidates for upstream repair review.

## Partial rows (9)

Mostly close/volume divergence on sparse symbols (SPDL 2017-06-18 volume
2859 vs floorsheet 954; MERO/SPDL 2020-06-29 volume gaps — likely partial
floorsheet capture those dates rather than register error). Retained as
review items; no disposition change.

## Convention note

Archive `close` semantics are period-dependent: pre-2025 rows match the
**last contract rate**; the 2025-07-28 batch matches **VWAP excluding
qty<10 contracts** (P129). The audit tests both and takes either match.
