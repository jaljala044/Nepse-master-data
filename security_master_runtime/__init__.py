"""Runtime security-master service — read-only, research scope.

Wraps the G12 effective-dated security master, the certified trading
calendar and the G13 lifecycle reassessment behind a small,
framework-agnostic query API. Agent-9 registers `router.dispatch`;
`contracts.py` carries the API contracts for Agent-9.1.

Honesty rules enforced here:
  - unresolved identities are preserved (never guessed);
  - snapshot status is never back-projected into history;
  - effective_to is empty for every row (no fabricated delist dates);
  - BENH-style quarantined records stay restricted;
  - corporate-action / suspension / owner gates are reported, never
    cleared by this service;
  - admitted_records is always 0.
"""
