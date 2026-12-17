# Dataset versions, lineage and revocation (STEP_33)

How a recording becomes training data, how we prove which data a model saw, and what happens
when someone withdraws consent.

## 1. The path

```text
public intake manifest (STEP_12)          reviewed call (STEP_24) + training permission (STEP_32)
        |  import-public                          |  GET /api/v1/training-records (admin)
        +---------------------+-------------------+
                              v
                 SourceRecord list: hashes, references, rights. No audio, text or names
                              |  python -m ml.datasets build   (rights filter -> group split)
                              v
     snapshot: samples.parquet + snapshot.json          card.json (counts only)
     Git-ignored, versioned by DVC in a private store    committed, registered in the platform
                              |  python -m ml.datasets verify  (on the day of training)
                              v
                        training job (STEP_34)
```

Audio and transcripts never leave their restricted store. A snapshot only names them.

## 2. Where each thing lives

| Item | Place | In Git? | Contains |
|---|---|---|---|
| Audio, transcripts | Platform storage / `data/datasets/<intake>/` | No | The restricted data |
| Source records | `data/datasets/sources/` | No | Hashes, opaque references, rights, dates |
| Snapshot | `data/datasets/versions/<name>/` | No | The same, plus the split and the group ledger |
| DVC cache and store | `.dvc/cache`, `.local/dvc-remote` | No | Copies of records and snapshots |
| Remote address | `.dvc/config.local` | No | Local path |
| `dvc.yaml`, `params.yaml`, `dvc.lock` | Repository root | Yes | Pipeline, explicit dates, file hashes |
| Card | `docs/data/cards/` | Yes (synthetic ones) | Counts, dates, dataset hash |
| Registry row | `dataset_versions` (PostgreSQL, RLS) | No | The card; append-only |

Hashes of recordings are pseudonymous, not anonymous: someone holding the audio could match
them. That is why records and snapshots stay private and only cards are shared.

## 3. Rules a sample must pass

Checked in this order; the first failing rule is counted on the card.

| Reason on the card | Meaning |
|---|---|
| `revoked` | Consent was withdrawn, or the sample is on the revocation list |
| `rights_not_approved` | Pending or denied, unknown basis, reviewed after the snapshot date, on legal hold, or the permission covers a different recording |
| `purpose_not_permitted` | Training or held-out evaluation is not allowed (includes the platform's evaluation partition) |
| `retention_expired` | `retention_until` is before the snapshot date |
| `label_not_verified` | No human-approved transcript with evidence |
| `held_out_group` | New sample sharing a recording, call or speaker with validation or test |
| `removed_at_source` | Was in the previous version and no longer exists |

If nothing passes, no version is written and the command fails.

## 4. Splits

Samples sharing a recording, conversation or speaker are joined, transitively, and the whole
group goes to one split. Groups are ordered by a seeded hash and divided about 80/10/10 **by
group count**, so sample counts and hours differ from 80/10/10.

A later version keeps every known assignment. New groups go to train. The group ledger keeps
held-out groups even after their samples are removed, so a removed test speaker cannot return
through another recording. The leakage count is recomputed when a snapshot is loaded, and a
snapshot with leakage cannot be created, loaded or registered.

Held-out sets can therefore only shrink. When validation or test becomes too small, start a
new dataset name with a new seed; never reshuffle an existing one.

## 5. The dataset hash

SHA-256 of the canonical JSON of the whole snapshot: every record, split, date, seed, ledger
entry and the parent's hash. Loading recomputes it, so an edited file is refused. Record this
hash with every model (STEP_34 and STEP_35).

## 6. When consent is withdrawn

1. An administrator records the refusal (`POST /api/v1/active-learning/permissions`,
   `consent_to_train: false`). It is append-only and takes effect at once.
2. `verify` refuses every snapshot containing the sample, when given a fresh export
   (`--source`) or the list (`--revoked`).
3. `build --parent <previous>` creates the next version without it. Other splits do not move.
4. `impact --revoked ids.txt <snapshots...>` prints each dataset hash containing the sample
   and how many. Models trained on those hashes need a decision: retrain, restrict or retire.
5. Erase the audio and transcript in their own store (STEP_24 `erase`, call retention).

What this does **not** do:

* It does not remove a person's influence from a model that was already trained.
* Old snapshots keep the hash and reference of the removed sample, as lineage evidence. If the
  erasure request covers these too, delete that version's folder and its DVC objects
  (`dvc gc`, then the store); the card and registry row contain counts only.
* It does not run by itself. No job watches for expiry or revocation.

## 7. Commands

Run inside the dataset image (`infrastructure/dataset-runner/Dockerfile`), from the
repository root:

```sh
python -m dvc repro                      # rebuild the synthetic v1 and v2
python -m dvc push && python -m dvc pull # private store, configured in .dvc/config.local
python -m ml.datasets import-public --manifest <m.json> --index <source-index.json> --out data/datasets/sources/<name>.json
python -m ml.datasets build --source data/datasets/sources/<name>.json --name <name> --seed <seed> \
  --as-of YYYY-MM-DD --out data/datasets/versions/<name>-v1 --card docs/data/cards/<name>-v1.json
python -m ml.datasets verify data/datasets/versions/<name>-v1 --today YYYY-MM-DD --source <fresh export>
python -m ml.datasets impact --revoked ids.txt data/datasets/versions/*
```

`--today` is explicit so checks are reproducible. The training job must pass the real date.

## 8. State on 2026-12-16

| Source | Samples | Permitted today | Why |
|---|---:|---:|---|
| Common Voice 22 French | 9 | **9**, STEP_34 pilot only | First retention ended on 2026-11-28; renewed on 2026-12-16 until 2027-01-31 |
| LibriSpeech | 3 | **0** | Rights and labels never reviewed |
| FLEURS, Casablanca, UniData, CREMA-D, MDER-MA | — | **0** | Evaluation only |

The owner answered "the best option" when asked about training data; the implementer chose the
renewal and recorded that delegation in the private renewal note. FLEURS, Casablanca, CREMA-D
and MDER-MA also passed 2026-11-28 and were **not** renewed: they may not be used, not even for
evaluation. Those clips are still on disk, because retention deletion is not automatic.

DVC gives versions, reproducibility and traceability. It does not grant rights, control access
or encrypt the store.
