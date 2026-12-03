# Owner Release Checklist — first authenticated canonical release

No programming knowledge needed beyond copying the commands below
into a terminal, one at a time, in order. Every step either prints a
clear `OK`/success message or stops with an `ERROR:` explaining what
to fix. **Nothing here approves data by itself** — each signature is
your explicit decision.

Budget: **$0**. Tools: Python 3 already installed. No purchases, no
accounts, no network calls required for signing.

---

## Step 0 — Prerequisites (one time)

- [ ] You are in the repository folder (`Nepse-master-data`).
- [ ] `python3 --version` prints 3.10 or newer.
- [ ] You have decided your **signer name** (e.g. your name — letters,
      digits, `-`, `_`, `.` only).

## Step 1 — Create your signing key (once)

```bash
mkdir -p ~/nepse-operator-keys && chmod 700 ~/nepse-operator-keys
python3 tools/operator_sign.py keygen \
    --out-dir ~/nepse-operator-keys \
    --signer "<your-name>" \
    --scope release_gate_approval,release_record_approval,identity_record_approval,duplicate_admission_policy
```

Expected: prints `key_id: k_...`, key file and keyring paths.

- [ ] Write down the `key_id` (`k_...`).
- [ ] **Back up** `~/nepse-operator-keys/` (both `.key` and
      `keyring.json`) to encrypted offline media. Without both,
      signatures cannot be recreated.

## Step 2 — Export the keyring in every terminal you use

```bash
export NEPSE_OPERATOR_KEYRING=~/nepse-operator-keys/keyring.json
```

## Step 3 — Review the human queue (optional GUI)

```bash
python3 tools/human_review_server.py \
    --key-file ~/nepse-operator-keys/<your-name>.key
```

Open <http://127.0.0.1:8777/>. Each of the 146 packages shows the
original vs proposed value, verified evidence hashes and a checklist.
Choose **DEFER** unless you have personally verified the source
document — DEFER is always safe. APPROVE/REJECT are your signed
decisions. Press Ctrl-C to stop the server when done.

## Step 4 — Sign the release-gate approval

Only after you have reviewed what the gate approval covers (the tier
report it binds is printed by the `request` step in
`docs/FIRST_RELEASE_PROCEDURE.md` §3):

```bash
python3 tools/release_gate.py request --root . --stamp <stamp> \
  --tiers evidence/exception_admission_tiers_<stamp>.json

python3 tools/operator_sign.py sign-gate \
  --key-file ~/nepse-operator-keys/<your-name>.key \
  --keyring $NEPSE_OPERATOR_KEYRING \
  --key-id <k_...> \
  --reviewer "<your-name>" \
  --rationale "<what you reviewed>" \
  --expires-at <future date, e.g. 2027-01-01T00:00:00+00:00> \
  --root .
```

Expected: `signed release_gate_approval -> .../evidence/release_gate_approval.json`

## Step 5 — Apply and certify

```bash
python3 tools/release_gate.py apply --root . --stamp <stamp>
python3 tools/canonical_release.py --root . certify \
  releases/generations/<generation> --stamp <new-stamp>
```

## Step 6 — Verify nothing was admitted without you

```bash
python3 tools/canonical_release.py --root . status releases/staging
python3 tools/operator_sign.py audit --root .
```

The audit log lists every signature you made (kind, reviewer,
expiry, payload hash). `admitted_records` must remain `0` until you
personally sign approvals.

## If something goes wrong

- `ERROR: ... inside the repository` — key/keyring must live outside
  the repo (Step 1 directory is correct).
- `ERROR: --expires-at is in the past` — pick a future date.
- `ERROR: scope ... does not authorize` — re-run keygen with the full
  `--scope` list from Step 1.
- Approval stops verifying — check Step 2 export, or whether the
  signer was removed from `keyring.json` (revocation).

## Never do

- Never paste `.key` contents or `keyring.json` into chat or tickets.
- Never commit files from `~/nepse-operator-keys/`.
- Never approve a package you have not read — DEFER is always valid.
