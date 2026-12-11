# Historical value certification v1

Owner-directed rules: separate OHLC, volume and turnover cross-verification from explicit manual owner verification. Two matching provider labels are not sufficient if the upstream lineage is shared or unknown. Exact decimal values, complete symbol/security ID/trading date and raw price basis are required. Conflicts remain visible and on HOLD; missing values are not imputed. A manual decision applies only to expressly verified fields. Owner-supplied values awaiting independent review are not automatically upgraded to owner-verified decisions.

The new helper is read-only. Its trusted caller must authenticate source bytes, provider lineage and owner decisions before use. The existing production admission gates, corporate actions, PIT, adjusted series and original ledger remain unchanged. No records are admitted by the helper. The nine owner-supplied dispositions in PR #108 remain subject to identity binding and their explicit conflict/no-trade restrictions. The local recovery evidence has not been imported or independently verified by this change.

Run: python -m unittest test_value_certification -v
