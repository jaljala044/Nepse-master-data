# Agent 8 — Agent 3 turnover overlay handoff

## Contract

The Agent-8 turnover consumers must not read the Agent-3 overlay CSV directly.
Before parsing any overlay row, each consumer now calls
`tools/a8_overlay_contract.py` and requires the adjacent
`<overlay>.manifest.json` completion receipt.

The verifier checks:

- exact manifest kind and `complete=true`;
- `admitted_records=0` and `production_eligible=false`;
- the manifest's overlay path resolves to the exact CLI input;
- the overlay SHA-256 matches the exact bytes read;
- if a summary is declared, both its path and SHA-256 are present and its
  bytes match.

It returns the parsed rows plus a binding record containing the manifest
path/hash and overlay path/hash. Agent-8 stage-1 qualification, stage-2
advancement and stage-3 final packaging include this binding in their output
evidence/package manifests.

## Required producer

The completion receipt is emitted by the Agent-3 follow-up PR #133:
https://github.com/jaljala044/Nepse-master-data/pull/133

The consumer requires the producer output and its adjacent completion receipt.
A legacy CSV without the receipt fails closed; it must not be silently treated
as a completed overlay.

## Validation

Run:

```bash
python -m unittest test_a8_overlay_contract.py
python -m unittest discover -p 'test_*.py'
python -m py_compile *.py tools/*.py
```

The adversarial tests cover valid binding, absent receipt, overlay tampering,
path substitution, nonzero admission, wrong manifest kind and summary tampering.

## Safety

This is an evidence-integrity handoff only. It does not adjudicate any turnover
candidate, restore the private staging archive, admit canonical records, or
authorize production activation. `admitted_records=0`; production remains HOLD.
