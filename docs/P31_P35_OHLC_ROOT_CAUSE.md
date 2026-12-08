# P31–P35 historical OHLC investigation — 2026-11-28

Actual default-branch SMC CSVs inspected, sorted by date; counts use OHLC geometry only. Previous means previous observed source row, not necessarily previous trading session.

|Symbol|SMC blob|Invalid|Open equals prior close|Close within range|First invalid|Last invalid|
|---|---|---:|---:|---:|---|---|
|AHPC|8adf41de96954d38e42f6353cb24a105d3e51082|588|570|578|2009-11-25|2020-08-05|
|SKBBL|6b68d4175aabf7b1561ab573f0ef569cba80ea55|379|374|378|2013-10-09|2019-05-05|
|API|d29d0442bac03704a80c25c87f23ba97515a9135|122|119|121|2015-11-18|2026-04-27|
|MERO|1b5ff863dc4710a795ea17ff8c8105a4e25f7256|102|97|100|2016-09-05|2026-04-24|
|SPDL|817626f0f8692e0578a713fc66ed00cca06acd37|53|42|42|2017-05-17|2026-04-28|

Total 1244 geometry failures, 1202 previous-close matches. Pattern supports suspected synthetic opening field; exact originating scraper not established. Starter same-date lookup returned no matches in these files; verify date coverage and schema before interpreting absence. No approved replacement values. All rows HOLD. Diagnostic code authored, not yet CI tested; it additionally flags nonpositive fields, so its totals may differ from geometry-only baseline. Never clamp, swap or forward fill. No raw edits or admissions.
