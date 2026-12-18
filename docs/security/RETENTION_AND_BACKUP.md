# Retention, deletion and encrypted backups (STEP_38)

## Retention

| Data | Kept for | How it is removed | Code |
|---|---|---|---|
| Calls, transcripts, reports, segments, jobs, reviews | `tenants.retention_days` (default 90) from the call time | An administrator runs `expire_calls(..., apply=True)` after a dry run. Linked rows go through database cascades | `services/api/db/repository.py:expire_calls` |
| Calls on legal hold | Until the hold is lifted | Never removed by the retention run | same |
| Transcription cache | Removed by its own run | `expire_cache` | same |
| Audit trails, decisions, training permissions | Kept (append-only) | Not removed by retention; deleting them needs a reviewed database change | migrations' append-only triggers |
| Uploaded audio in temporary folders | The request | Deleted when the request ends | `services/api/app.py:analyze` |
| Evaluation and training datasets | Until their licence or permission date | Use is refused after `retention_until`; files are removed by an operator | `src/datasets/manifest.py` |

Removal is **not automatic**: there is no scheduler. This is deliberate for now (a mistake
deletes customer data), but it means retention depends on an operator. STEP_40 adds the
runbook.

## Deletion requests

To delete one customer's data before its retention date: find the calls, lift any legal hold
only with approval, run `expire_calls` with a cutoff covering them, then record the request
outside the database. Training permissions can be revoked; a model already trained on the call
is not "untrained", so it must be retired if the permission is withdrawn. This is a residual
legal risk.

## Encrypted backups

```sh
python -m src.security.backup_crypto new-key --key /secure/place/project28-backup.key
pg_dump ... > db.dump
python -m src.security.backup_crypto encrypt --key /secure/place/project28-backup.key --input db.dump --output db.dump.p28
python -m src.security.backup_crypto decrypt --key /secure/place/project28-backup.key --input db.dump.p28 --output restored.dump
```

* AES-256-GCM, 1 MiB chunks, a random 96-bit nonce per chunk. Each chunk authenticates its
  position and whether it is the last, so changed, reordered, removed or appended data is
  refused.
* The key file must never be stored with the backups. Losing it makes the backups unreadable.
* The command refuses to replace an existing key or output file.
* Set `PROJECT28_BACKUP_KEY_FILE` so the Access and privacy page reports the key as configured.
