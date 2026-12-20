# Security runbook

Status: STEP_45, 2026-12-20. What to do when something goes wrong. Background:
[threat model](THREAT_MODEL.md), [retention and backups](RETENTION_AND_BACKUP.md),
[failure runbook](../operations/RUNBOOK.md).

**None of these procedures has been rehearsed as a full incident.** The technical checks behind
them are tested (`tests/security`, `tests/failure`).

| Situation | Do this | Why it works |
|---|---|---|
| An access token leaked | Disable the person (`users.enabled = false`, database administrator). They are refused at the next request | Every request checks the account; a token lasts 60 minutes at most |
| The signing key leaked | Local stack: stop it, replace `oidc_private_key.pem` and `oidc_public_key.pem`, restart the API. Real provider: rotate the key there | Tokens signed by the old key are refused |
| A database, Redis or storage password leaked | Change it **in the service first**, then in `.local/compose/`, then restart | `compose_secrets` never overwrites a file, and an existing volume keeps its old password |
| Personal data seen in a transcript | Restrict access to the call, then follow the deletion procedure | Names and street addresses are **not** redacted automatically |
| A person withdraws consent during a live call | They untick it, or anyone ends the call | Analysis stops and queued audio is discarded |
| A person withdraws training consent | Withdraw it on the review page. Find the dataset versions that contain the call; retire any model trained on them | Withdrawal blocks future datasets, but does not change a trained model |
| A model misbehaves | Roll back in Model lab (administrator) | The previous version is restored after its hash is checked |
| Suspected data theft | Stop the API, keep the audit records and logs, call the data owner | Audit tables refuse changes by the application |

## Before any use with real customers

1. Encrypt stored audio (open high risk).
2. Detect names and addresses, or restrict who can read transcripts (open high risk).
3. Connect a real identity provider. The local token script is for development only.
4. Schedule encrypted backups and test a restore that includes the audio.
5. Complete a data protection impact assessment and agree retention periods.
6. Rehearse this page.
