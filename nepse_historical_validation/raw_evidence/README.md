# NEPSE trading-calendar evidence

Baseline was fetched from jaljala044/nepse-elite-ai-scanner-pro main, Git blob c5fe82bea1796fd14a004878c1c7178a75c0bf31. The same path returned 404 in nepse-smc-data. Baseline counts are 3,630 project opens, 40 closures and one exceptional closure. Reconciliation is an evidence overlay requiring admission review.

- Official history, unfiltered with 500 items per page, showed one page with 229 positive-transaction records from 2025-11-27 to 2026-11-27. This is the observed unfiltered listing range. It does not establish the full exchange archive or whether an earlier date filter can retrieve older rows.
- AskNepse calendar has 2116 collected dates from 2021-02-13 to 2026-11-29. Magh 2078 is the earliest sampled month with a market-open label, on 2022-01-25. The preceding sampled months show no market-open labels, although the interface renders earlier dates. The absolute navigation limit is unverified. Calendar observance text can describe a festival without giving an exchange closure reason.
- AskNepse floorsheet picker advertises 2024-09-08 through 2026-11-27. A date bounds attribute alone does not establish historical contract coverage.
- AskNepse floorsheets have 10 dated observations. Totals are provider-reported, with a sample dated contract. There is no execution timestamp column in the observed table. No independence credit is assigned to matching exchange-derived totals.
- The exchange history matched the YONEPSE market-history mirror on all 229 dates and all five business fields. The mirror is derived from the exchange and adds no independent vote. Git blob d536489a82848d470d7b2caf40bceb012f97f124.
- Browser observations preserve the extracted displayed rows. No original official bulk download or HTTP response body was acquired. The browser capability exposes console logs, without a Fetch/XHR inspector. No documented AskNepse bulk endpoint or export was established.
- The source cutoff is 2026-11-29. The baseline includes some later dated, already published closure records.
- Classifications: {'CONFLICT': 1, 'EXCHANGE_VERIFIED_OPEN': 229, 'NO_SESSION_RECORDED': 87, 'SINGLE_SOURCE_OPEN': 3401, 'UNKNOWN': 66, 'VERIFIED_CLOSED': 40, 'VERIFIED_EXCEPTIONAL_CLOSED': 1, 'WEEKEND': 582}
- Official dates already in project open baseline: 229. Official dates absent from baseline: 0.
- Verified exchange-open classifications require strictly positive official transaction counts. Conflicting dated closure assertions are retained for review.

## Historical schedules

- May 2022: Monday–Friday trial schedule with Sunday off. https://www.sharesansar.com/newsdetail/nepse-to-be-opened-for-5-days-monday-friday-from-coming-jestha-2022-05-06
- June 2022: Sunday–Friday, Friday 11:00–13:00 NPT and other trading days 11:00–15:00. https://www.sharesansar.com/newsdetail/from-ashad-shares-will-be-traded-six-days-a-week-sunday-friday-2022-06-16
- From Ashoj 2079: Sunday–Thursday restored. https://www.sharesansar.com/newsdetail/nepse-decides-to-close-stock-trading-on-fridays-from-ashoj-2022-09-04
- April 2026: Monday–Friday restored with regular trading hours. The exchange table records 141,036 transactions on Sunday April 5 and 97,480 on Friday April 10, on opposite sides of the change. https://www.sharesansar.com/newsdetail/nepal-stock-exchange-opens-monday-to-friday-under-new-government-timings-2026-04-08
- Schedule rules are context. Dated observations govern individual dates.
