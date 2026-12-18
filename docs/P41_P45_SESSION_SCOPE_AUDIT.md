# P41–P45 session-scope evidence audit — 2026-11-28

P41: workflow 46143801000 passed at e1a748206ae250d68b849579f893196011fd1ba3.

P42: historical ATO existed by 2011 (https://www.sharesansar.com/newsdetail/faq); 2021 reporting describes reduction to 2% (https://www.investopaper.com/news/share-price-fluctuation-limit-reduced-to-2-percent-in-pre-opening-session/); April 2026 amendment reports 5% opening band and separate queued orders (https://thehimalayantimes.com/business/nepse-amends-trading-regulations-introduces-pre-market-order-queuing-and-tighter-circuit-breaker-rules). Exact earlier effective dates and provider session-field semantics remain unknown. Do not treat an order quote as an execution.

P43: retrieved ShareSansar-derived srijankarki07/nepse-data daily CSVs: 2013-10-08 blob 41681e482a4da7254d300146e14497f7ddea8965, SKBBL 550/605/550/605 volume 2783; 2013-10-09 blob 93efb5eae1c1a697a2134be2cae271040ac2c76c, 605/665/617/665 volume 16506; 2013-10-10 blob b09d3552d13a2acb290bb64c69339a1553f6d376, 665/718/652/690 volume 23565. Same upstream lineage possible; no independent execution evidence or correction.

P44: 2026-04-29 daily CSV blob 67050dc3399900357758bedaf9578dd2f3c66594 reproduces BGWT 740/731/718/730 volume1573 and HRL 685.5/685/676.1/679.2 volume74867. Candidate YONEPSE floorsheet blob 18248f695e7ba8f537176f36629a10ea5bddc7de returned empty content via connector; do not infer absence of trades.

P45: rechecked 13 current SMC equity CSVs, date-sorted, geometry-only failures. Counts below are overlapping hypotheses, not cause determinations.

|Symbol|Invalid|Previous-close match|Mixed-session candidate|Zero open|Range/close conflict|
|---|---:|---:|---:|---:|---:|
|AHPC|588|570|578|0|10|
|SKBBL|379|374|378|0|1|
|API|122|119|120|1|1|
|MERO|102|97|99|1|2|
|SPDL|53|42|42|0|11|
|CHL|45|44|43|1|1|
|HIDCL|30|29|28|1|1|
|RADHI|2|1|2|0|0|
|RAWA|2|2|2|0|0|
|UAIL|2|2|2|0|0|
|UNHPL|2|2|1|0|1|
|BGWT|1|1|1|0|0|
|HRL|1|1|1|0|0|
|Total|1329|1284|1297|4|28|

No original data changed. All remain HOLD. A qualifying correction requires dated provider field semantics and session-tagged or chronologically complete execution evidence; close, LTP and VWAP remain distinct. No automatic correction, scanner promotion or release. P43/P44 exact execution confirmation and P42 effective-date completeness remain pending.
