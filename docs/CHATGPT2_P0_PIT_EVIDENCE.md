# P0 PIT evidence candidate contract

Based on master PR #96 3eb9dec0ce3cd9ea70b4e4185cd8da711a2d4ae8, producer PR #81 eada8daa72dad532a770e9542dbf4fce6c507669, scanner #566 d2bd1be661c7457a3a9fced1ee3c025e65ef4d7f and #583 e274621fc9bba3af08e8e8c493389f5bc306c50f.

T01: P278 contains a timestamp-check comment but no actual timestamp comparison; scanner point_in_time.py only checks available_at. This standalone producer candidate gate does not replace existing consumer or release gates.
T02: reuse full-ledger audit: 211311 PIT-unverified keys, 204 symbols; ledger has no source identifier or timestamp fields. t09 mazinod13/yonepse evidence measures transaction chronology, not original publication/availability. CA OCR ledger is unverified. Source-level key joins remain missing.
T03/T04: separate trade date, published_at, retrieved_at, evidence_available_at, revision_published_at. Strict offset timestamps, Nepal date from IANA zone, trusted verified-session close rather than guessed weekly calendar.
T05: conservative contemporaneous capture only; later retrieval cannot prove historical availability. No archive attestation pathway yet.
T06: corrected and adjusted versions are withheld entirely until immutable version-chain review exists. No assertion of complete revision handling.
T07: trusted external manifest digest, candidate canonical JSON digest, exact source bytes digest, record key, release/generation IDs, verified session close and review evidence required. External authority must authenticate manifest and attest source-to-record extraction; hash consistency alone cannot prove source claims. Candidate is review-only, never admitted.
T08: synthetic regression suite and full immutable ledger unresolved register in CI. 
T09: existing chart and research quarantine contracts from #583 reused; no consumer modifications. End-to-end exact integrated-head verification remains Agent 6/9/11 scope.
T10: register generated from committed ledger, reproducible SHA-256, empty timestamps retained; no source invented. CI outputs register digest and summary; full register can be regenerated. No raw data changes.
Independent acceptance remains 14/40. Production HOLD; AI/BUY disabled; admitted_records=0; no paid infrastructure authorized.
