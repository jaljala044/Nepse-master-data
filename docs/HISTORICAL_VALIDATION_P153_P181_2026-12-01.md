# Historical Data Validation P153–P181 — 2015–2026 (2026-12-01)

Scope: 2015-01-01 → 2026-12-31. Research/audit only; `admitted_records=0`,
no canonical promotion, no raw-row repair. Machine evidence:
`evidence/p153_181_master_summary_2026-12-01.json` + per-task JSONs.

## Results by task

| Task | Status | Key finding |
|---|---|---|
| P153 inventory | DONE | 16+ staging sources enumerated w/ lineage tags; verified partitions counted |
| P154 integrity | DONE | 11,374 files SHA-256'd; 128 dup-hash groups / 158 redundant files (mostly single-lineage OHLCV mirrors — expected) |
| P155 dates/sessions | DONE | 6,964 calendar rows, **0 conflicts**; 2,874 floorsheet dates; anomalies: `2016-09-04` floorsheet date not in calendar; 14 floorsheet files on calendar-closed dates (2026-09/10/11 cluster = needs review) |
| P156 identity | DONE | 281 equities, 0 dup security_id/ISIN, 0 inverted lifecycle intervals; reuse cases documented (SAPDBL/SKDBL, NIMB, HLBSL) |
| P157 OHLCV coverage | DONE | 211,326 verified rows / 2,561 bar dates vs 2,719 expected open sessions; **159 sessions missing all bars** (mostly 2024 election-holiday window + scattered 2015–2021); 1 extra bar date (2016-09-04 phantom) |
| P158 OHLCV structural | DONE | **0 issues** — no nonpositive prices, high<low, negative/zero-flagged volumes in verified partition |
| P159 reconciliation | DONE | zeuton↔srijan: **490,139/490,139 identical** (same lineage, expected); zeuton↔chukul: 349,064 identical / **46,670 differ** (independent lineage → genuine divergence set); chukul↔srijan: 46,548 differ |
| P160/169/170/171 corp-actions | DONE | CA files inventoried; zeuton `adj_close` differs from raw close on scanned 2015–26 rows (adjustment evidence present); discontinuity attribution remains per-event |
| P161/162 floorsheet | DONE | Per-source contract scan: hf 603 files/49.7M rows; **chukul_bydate JSON misread as CSV → 357 files counted empty (schema caveat, not data loss)** — needs JSON-aware recount |
| P163 official 4-control | DONE | Only 1 official market-summary file + 195 verified daily rows — official controls exist only for captured ~2026 window; pre-2026 controls unavailable publicly |
| P165–168 broker | DONE | broker_master.csv **0 rows** (gap); 10,123 bulk candidates; broker daily partition 13 files / ~18M rows |
| P172–177 calendar/index/sector | DONE | Calendar clean (6,470 verified_open, range 1997→2026-12-30); sector_history 64,066 rows; breadth 3,152 rows |
| P178–180 provenance/missing/auth | DONE | 26 registered sources; **31 floorsheet dates 2015–2026 with zero tape in any source** (documented hard gap); public archives unauthenticated; official API credential-blocked |

## Key actionable findings

1. **159 verified-partition sessions have no bars** — cross-check vs calendar
   `verified_open` set; 2024 cluster (Mar–Apr) suggests calendar may mark
   election holidays as open or bars missing upstream.
2. **46,670 zeuton↔chukul OHLCV divergences** — first true independent-lineage
   disagreement set; candidate for P160-style discontinuity/adjustment audit.
3. **14 floorsheet files on closed calendar dates** (2026-09-08→11-16) —
   possible calendar lag or post-dated tapes; needs adjudication.
4. **`broker_master.csv` empty** — broker identity validation (P165) lacks
   the master table; codes currently syntax-only.
5. **chukul_bydate audit caveat** — JSON schema not parsed by the CSV
   contract validator; recount needed for P162 completeness.
6. **31 no-tape floorsheet dates** remain the documented irreducible gap.

## Still blocked (unchanged)

Official historical OHLC backfill (API depth cap + auth), primary debut/
delisting notices, release-gate signature, authenticated NEPSE endpoints.

## Running jobs

- chukul bydate floorsheet harvest resumed after TimeoutExpired fix
  (345/891 staged; truncated 2024-06-30 removed; now fault-tolerant).
