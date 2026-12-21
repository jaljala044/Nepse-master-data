# N3/N4 — Equity-only repeat matrix + lifecycle/calendar impact

Date: 2026-11-29

## N3 — Equity-only repeat-pair matrix

`evidence/repeat_pair_adjudication_2026-11-29.csv` covers **483 symbols**;
**208 are not in the 281-equity register** — bonds (B/PO/D-suffix
tickers: NIBD84, SDLBSL, NICAD85…), mutual funds (C30MF, CMF1/2),
rights/warrants. They were quarantined conservatively but are outside
the equity admission universe.

Equity-only subset written to
`evidence/repeat_pair_adjudication_equity_only_2026-11-29.csv`:
**150,674 pairs** (of 196,784 total) across register symbols.
Verdicts: CALENDAR_COVERAGE_GAP_REVIEW 113,088 ·
SUSPECT_CURRENT_NON_SESSION 23,897 · BOTH_NON_SESSION_REVIEW 13,677 ·
SUSPECT_PREVIOUS 0 · UNRESOLVED 12.

Note: with the calendar now extended to 1997 (6,964 sessions), the
147k CALENDAR_COVERAGE_GAP verdicts computed against the OLD calendar
are stale — a rerun of `tools/repeat_pair_adjudication.py` against the
extended feed would reclassify most as resolved sessions. That rerun is
the correct next step (quarantine feed itself is unchanged — conservative).

## N4 — Unverified lifecycle vs extended calendar

Checked all 77 currently-unverified equities against the extended
calendar: every sweep agreement date that falls in 2012+ was already
`verified_open`; the calendar extension added pre-2012 sessions but the
only pre-2012 candidates (ADBL, ALICL) carry a zeuton dissent and AHPC
was already promoted. **Net new promotion candidates from the calendar
extension: 0.** The binding constraint remains archive disagreement /
missing primary notices, not session verification.
