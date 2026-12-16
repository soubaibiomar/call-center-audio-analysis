# STEP_33 — Version permission-checked audio datasets with DVC

**DONE — PASS WITH LIMITATIONS.** The three gates pass: dataset hashes are recorded, split
leakage checks pass, and no PII, secret or audio is committed.

Limitations:

* **No real sample may be used for training today.** The only approved training data (9 Common
  Voice French clips) reached the end of its retention on 2026-11-28. The pipeline refuses it,
  which is the intended behaviour. The versions shown here are **synthetic metadata**.
* **Revocation does not change a trained model.** The pipeline names the affected dataset
  versions; retraining or retiring a model is a separate decision.
* **Nothing watches for expiry or revocation.** The check runs when someone builds, verifies
  or trains.

| Field | Value |
|---|---|
| Step / owner | STEP_33, lead ML (snapshots, DVC), with Platform (registry, API, UI). Executed by Claude Code (Opus 5.5) |
| Date | 2026-12-16 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `1fff533` (STEP_32) |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | Windows 11 and Chrome for the frontend; ruff and mypy in the Python 3.11 venv; DVC, PyArrow and all pytest runs in Linux containers (`project28-dataset-runner:py311`, built on the test runner). PostgreSQL `pgvector/pgvector:0.8.0-pg17`, isolated database `project28_step33_test_20261216_213352` at revision `0010_dataset_versions` |

No training, push, deployment, dataset or model download took place. DVC 3.67.1 and PyArrow
26.0.1 were downloaded from PyPI into the container image only.

**Environment incident.** The project's native TypeScript compiler (`tsc.exe`, TypeScript
7.0.2) disappeared from `node_modules` at 11:35 on 2026-12-14, less than a minute after its
last successful run. Windows Defender logged no detection. Norton 360 is installed, so a
Norton quarantine is the likely cause, but this was **not confirmed**. The file was not
restored and Norton was not touched. Types were checked with the JavaScript compiler bundled
in VS Code (TypeScript **6.0.3**, not the pinned 7.0.2), and an injected error was used to
confirm that the check really fails. `npm run typecheck` and `npm run build` therefore do not
run on this host until the owner reviews the quarantine.

## 1. Goal and plain-English explanation

**Goal.** Be able to answer three questions about any future model: exactly which recordings
was it trained on, were we allowed to use them, and what do we do when someone says no?

**Problem solved.** Until now the project had a split planner for one public manifest. It
stopped on the first ineligible record, and its README said that revocation "must be handled
separately". Platform reviews had their own export without language, speaker links or a frozen
split. Nothing recorded which data a model had seen.

**What was done:**

1. `ml/datasets/snapshot.py`: one record format for public clips and platform calls, a rights
   filter that counts each exclusion, stable splits by speaker and call, a dataset hash, a
   gate to run right before training, and a list of versions touched by a revocation.
2. `ml/datasets/store.py`: snapshots saved as Parquet plus a JSON header. Loading recomputes
   the hash and refuses an edited file.
3. `python -m ml.datasets`: `fixture`, `import-public`, `build`, `verify`, `impact`.
4. DVC: `dvc.yaml` builds a synthetic v1, then v2 after revoking three samples. Snapshots go
   to a private local store. Git holds file hashes and aggregate cards only.
5. Platform: `GET /training-records` (admin) exports reviewed calls with their **current**
   permission; `POST` and `GET /dataset-versions` register and list cards in an append-only
   table (migration `0010`).
6. Model lab: a "Training dataset versions" table with version, permission, languages, splits,
   origin and exclusions. No audio, transcript or sample name.
7. `docs/data/DATA_LINEAGE.md`: the rules, the revocation procedure and its limits.

**Not done:** no training (STEP_34); no scheduled expiry job; no remote DVC storage (it would
send private hashes outside); no deletion of the expired clips (the owner's decision).

## 2. Upstream vs implementation

| Feature | Upstream `fed4b61` | Before STEP_33 | STEP_33 | Compatible? |
|---|---|---|---|---|
| Dataset versions | None | One JSON lock for one public manifest (STEP_12) | Immutable snapshots with a parent hash, DVC versions and a registry | Additive |
| Split planning | None | `plan_splits` | Its core extracted as `split_components` in `src/datasets/split.py`, used by both | Yes. Old and new code gave identical output on the real Common Voice manifest, equal to the stored lock |
| Ineligible record | — | Whole manifest rejected | `plan_splits` unchanged; snapshots exclude the sample and count the reason | Additive |
| Revocation | None | Stops annotation (STEP_32) | Also blocks training on existing versions and the next version | Additive |
| API | Gradio | 60 paths | 62 paths; new schemas `Card`, `DatasetVersionPage`, `DatasetVersionView`, `SourceRecord`, `SplitCount`, `TrainingRecords` | Additive: no existing OpenAPI key removed or changed (JSON walk) |
| Persistence | — | Schema `0009` | `0010_dataset_versions` | Additive |
| Model lab | None | Models, receipts | Dataset table. Non-admins now see "visible to administrators" instead of a failed request for the model registry | The registry API was already admin-only and still is |

**Git:** `evidence/step33-20261216/git-*.txt`.

## 3. Files

| Path | Status | Purpose / interface | Tested by |
|---|---|---|---|
| `src/datasets/split.py` | modified | `split_components(samples, seed, prior)` extracted from `plan_splits` | `tests/datasets/test_manifest_and_split.py`; before/after comparison |
| `ml/datasets/snapshot.py` | created | `SourceRecord`, `Snapshot`, `Card`, `build`, `exclusion`, `leakage`, `assert_usable`, `affected`, `card`, `from_manifest` | `test_snapshot.py` |
| `ml/datasets/store.py` | created | `save`, `load`, Arrow `SCHEMA` | `test_store.py` |
| `ml/datasets/fixture.py` | created | `synthetic_records(60)` | All tests, DVC pipeline |
| `ml/datasets/__main__.py` | created | Command line | `test_store.py`, executed |
| `ml/datasets/pipeline/synthetic-revoked.txt` | created | Three synthetic ids to revoke | DVC pipeline |
| `dvc.yaml`, `dvc.lock`, `params.yaml`, `.dvc/`, `.dvcignore` | created | Pipeline, recorded hashes, explicit dates, DVC configuration (analytics off) | `dvc-roundtrip.txt` |
| `.gitattributes` | created | LF for DVC inputs: DVC hashes bytes, so CRLF would invalidate `dvc.lock` | `dvc status` |
| `infrastructure/dataset-runner/Dockerfile` | created | Test runner + DVC + PyArrow, existing pins kept | `pip check` |
| `pyproject.toml` | modified | Optional `datasets` extra; mypy override for untyped `pyarrow` | mypy |
| `docs/data/cards/synthetic-v1.json`, `-v2.json` | created | Aggregate cards | UI test, preview |
| `docs/data/DATA_LINEAGE.md` | created | Rules and procedures | — |
| `migrations/versions/0010_dataset_versions.py`; `services/api/db/{models,admin,settings}.py` | created / modified | Append-only table, RLS, grants, revision | `test_registry.py` |
| `services/api/datasets/{contracts,service,router}.py`; `services/api/app.py` | created / modified | 3 operations on 2 paths | `test_registry.py` |
| `services/api/review_queue/service.py` | modified | `latest_permissions` made public for reuse | STEP_32 tests |
| `tests/dataset_versions/*` | created | Rules, store, command line, PostgreSQL | Executed |
| `tests/api/test_api.py`, `tests/coaching/test_workflow.py` | modified | Path count 62; `review()` accepts a checksum | Executed |
| `docs/api/openapi.json`, `apps/web/scripts/generate-api.mjs`, `apps/web/src/lib/api/*` | modified | Contracts, generated types, GET allowlist | `api:check` |
| `apps/web/src/features/learning/DatasetVersions.tsx`, `learning.css` | created / modified | The table | `datasets.test.tsx`, browser |
| `features/models/ModelsPage.tsx`, `features/workspace/ReportWorkspace.tsx` | modified | Table mounted; keyboard-scrollable tables | Browser, axe |
| `scripts/preview_workspace.py`, `tests/frontend/dataset_versions.mjs` | modified / created | Preview 33 (port 8804) and browser test | Executed |

The tests are in `tests/dataset_versions/`, not the proposed `tests/datasets/`: they reuse the
PostgreSQL fixtures through a `conftest.py` that the pure dataset tests should not depend on.

## 4. Code explanation

### 4.1 Who may enter (`exclusion`)

```python
if record.sample_id in revoked or record.rights_status == "revoked":
    return "revoked"
if record.rights_status != "approved" or record.rights_basis == "unknown" or record.reviewed_on > as_of:
    return "rights_not_approved"
if not (record.train and record.evaluate):
    return "purpose_not_permitted"
if record.retention_until < as_of:
    return "retention_expired"
if record.label_status != "human_verified" or not record.label_evidence_ref:
    return "label_not_verified"
```

* Revocation is checked first, so it is always reported as such.
* Approval recorded after the snapshot date does not count: a backdated snapshot cannot use a
  later permission.
* Both purposes are required, because some samples will be held out for evaluation.
* `as_of` is explicit. The same inputs give the same hash on any day.

### 4.2 Splits that never move (`build`)

1. Each sample has keys: its recording, conversation and speakers, all hashed.
2. `split_components` joins samples sharing a key (union-find), orders the groups by a seeded
   hash and divides about 80/10/10 by group count.
3. With a parent version, known samples keep their split and new groups go to train.
4. A new sample sharing a key with a held-out group is excluded (`held_out_group`).
5. `group_splits` remembers every key ever assigned, even after removals. Otherwise, a removed
   test speaker could return in train through another call.
6. A known id with a different recording or speaker raises an error instead of being re-split.

### 4.3 The hash (`Snapshot.sha256`, `store.load`)

Canonical JSON (sorted keys, fixed separators) of every field, then SHA-256. The Parquet file
is not the identity, because another PyArrow version could write different bytes for the same
rows. `load` rebuilds the snapshot, which re-runs the leakage validator, then compares hashes.

### 4.4 The gate before training (`assert_usable`)

Checks expiry on the real day, the revocation list and, when given a fresh export, that each
sample still exists, has the same audio, transcript and group links, and is still permitted.
The error contains counts only. STEP_34 must call it before the first optimizer step.

### 4.5 Platform export (`services/api/datasets/service.py`)

`approved` requires the latest permission row to grant training, for the same recording
checksum, on a call without legal hold. A refusal after a grant gives `revoked`; a refusal
alone gives `denied`; no row gives `pending`. Evaluation-partition reviews export
`train: false`. `retention_until` is the day before the call expires, so the last partial day
is never used. The response sets `truncated` above 5,000 reviews, and the command line refuses
a truncated export: silently missing rows would look like deletions.

### 4.6 Registry

`dataset_versions` stores the card only. Row-level security, `SELECT, INSERT` grants and a
trigger refusing `UPDATE` and `DELETE`. The API rejects leakage, inconsistent totals (422),
unknown parents and duplicates (409), and other roles (403). Status is computed on read:
`expired` once the earliest retention date has passed, `superseded` when a child exists.

**Limit:** the registry trusts the administrator's card. It checks that totals are consistent,
not that the card matches a snapshot, which the server never sees.

## 5. Imports and dependencies

| Import | Origin / version | Use | Alternative |
|---|---|---|---|
| `dvc` (command line only) | Third-party 3.67.1 | Pipeline, file versions, private store | Git LFS: no pipeline, and pushes content to the Git host |
| `pyarrow as pa` | Third-party 26.0.1 | `pa.schema`, `pa.Table.from_pylist`: typed columns | pandas: heavier, looser types |
| `pyarrow.parquet as pq` | Same | `write_table`, `read_table` | JSON lines: larger, untyped |
| `argparse`, `json`, `pathlib.Path`, `datetime.date` | stdlib | Command line, files, dates | — |
| `hashlib` | stdlib | SHA-256 of snapshots and keys | — |
| `collections.Counter`, `defaultdict` | stdlib | Exclusion and split counts | — |
| `typing.Literal`, `get_args` | stdlib | Closed lists of reasons and splits | `Enum` |
| `pydantic.TypeAdapter`, `ConfigDict`, `Field`, `model_validator`, `ValidationError` | Third-party, already pinned | Strict records; consistency rules | — |
| `src.datasets.manifest`, `src.datasets.split` | Local (STEP_12) | Shared types, manifest, grouping | — |
| `sqlalchemy`, `fastapi`, `alembic` | Third-party, already pinned | Registry | — |

DVC would have upgraded the pinned `python-dotenv`. The image installs it with the existing
versions as constraints, and `pip check` passes. The services do not need DVC or PyArrow.

## 6. Concepts

**DVC.** Git for data files. Git stores a small text file (`dvc.lock`) with each file's hash;
the data goes to separate storage. `dvc repro` rebuilds only what changed. `dvc pull` fetches
the files matching the current commit. Example: the synthetic snapshots were deleted along
with the cache, then restored by `dvc pull` with identical hashes.

**Parquet manifest.** A manifest lists what is in a dataset. Parquet stores that list by
column with fixed types, so `duration_seconds` is always a number and a missing required value
is refused. Like a spreadsheet whose columns cannot be mistyped.

**Lineage.** The chain from model back to people's recordings: model → dataset hash → samples
→ permission record. It works in both directions: from a withdrawn consent, `impact` finds the
dataset hashes, hence the models.

**Privacy deletion.** Deleting a file is not enough: copies may be in caches, snapshots and
model weights. Here snapshots hold references rather than content, so erasing the original
erases the content. What remains in a model's weights cannot be deleted this way.

**Leakage.** If the same speaker is in train and test, the model is tested on a voice it
already knows and the score looks better than reality. Example: speaker S has calls A and B;
A in train and B in test counts as one leak. Grouping by speaker prevents it.

**Why this fits a 2-person, 8-week build.** One small module, a local store and no server to
run. lakeFS or Delta Lake need infrastructure this volume does not justify.

## 7. Data, privacy and security

* **Committed to Git:** synthetic cards, file hashes, code. Not committed: records, snapshots,
  DVC store, audio, transcripts (`git check-ignore` verified).
* **Pseudonymous data.** Recording hashes are linkable by someone who has the audio. Snapshots
  and the admin export are restricted data.
* **Browser.** The table receives cards only. The browser test asserts that no audio request,
  audio player, sample id or training-record request occurs.
* **Roles.** Export and register: admin. List: supervisor and admin. Agents: 403, and the page
  makes no request.
* **Errors** print counts, never rejected values (tested with a private-looking value).
* **DVC analytics** are disabled in the image and in `.dvc/config`.
* **Real data handled:** the 9 Common Voice records were converted to hashes and refused. A
  historical build dated 2026-11-01, inside the approved period, was made under `.local/` only
  to check the adapter (4 train / 2 validation / 3 test); `verify` on today's date refuses it.

## 8. Verification

| Command | Exit | Pass | Fail | Skip | Evidence |
|---|---:|---:|---:|---:|---|
| `pytest tests/dataset_versions tests/active_learning tests/api/test_api.py` (Linux, PostgreSQL 0010, 60 s, final code) | 0 | **75** | 0 | 0 | `dataset-api-tests.txt` |
| `pytest tests -rfEs` (full, Linux, 360 s) | 1 | **641** | 21 (+10 errors) | 12 | `backend-tests.txt`. **Identical failing set to STEP_32** (compared with `diff`): workers 15 (no Redis/MinIO), emotion evaluation 4 (scikit-learn absent), runtime provisioning 1, dataset CLI 1 and repository fingerprint 10 errors (no `git` in the image). Run just before the last edit (speaker-link check in the gate); the affected tests were rerun above |
| `ruff check` / `ruff format --check` (297 files) | 0 / 0 | — | — | — | `ruff.txt`, `ruff-format.txt` |
| `mypy src services ml` (strict, 138 files) | 0 | — | — | — | `mypy.txt` |
| `npx vitest run` | 0 | **74** (13 files) | 0 | 0 | `frontend-tests.txt` |
| `npm run lint` / `api:check` / both builds | 0 / 0 / 0 | — | — | — | `frontend-*.txt` |
| Type check with TypeScript 6.0.3 (see incident) | 0 | — | — | — | `frontend-typecheck.txt`; `npm run typecheck` itself **could not run** |
| `node tests/frontend/dataset_versions.mjs` | 0 | **3 scenarios** | 0 | — | `browser-results.json`; 4 screenshots, 4 axe scans, **0 violations** |
| DVC: status, forced rebuild, push, delete, pull, verify, impact | 0 (and 1 for the expected refusal) | — | — | — | `dvc-roundtrip.txt` |

**Done gate:**

- [x] **Dataset hash recorded.** v1 `db6790f4011f…`, v2 `f2152d56781f…`, in full on the cards and in `snapshot.json`. A forced rebuild left `dvc.lock` byte-identical.
- [x] **Split leakage checks pass.** 0 in both versions. A test moves one speaker's sample to
  another split: the count becomes 1 and the snapshot is refused.
- [x] **No PII, secret or audio committed.** Staged files are metadata, code and screenshots of
  synthetic data; detect-secrets run on staged files.

**Problems found and fixed:**

* The API rejected every card (422): strict mode refuses date strings once FastAPI has parsed
  the JSON. Only `Card` is relaxed; unknown fields and wrong totals are still refused.
* Screenshots showed a literal `·` and exclusion counts separated from their labels,
  which the unit tests had missed. Fixed, with an assertion added.
* Supervisors saw a "Permission required" error on Model lab, because the page requested an
  admin-only list. It now explains this without sending the request.
* Axe found two existing tables that keyboard users could not scroll on mobile. Fixed.
* The gate compared audio and transcript but not speaker links. A corrected link could have
  hidden leakage in a frozen version. Now compared and tested.

## 9. Analytics

Conditions: synthetic metadata (60 records, seed `synthetic-v1`), CPU, one run; results are
deterministic, so there is no interval. These numbers test the rules and say nothing about
real data.

| Metric | Baseline | Actual | Formula / interpretation |
|---|---|---|---|
| **Dataset count by language**, synthetic | v1: ar-MA 10, en 17, fr 24 (51) | v2 after revocation: ar-MA 10, en 16, fr 22 (48) | Samples in the snapshot per language |
| **Dataset count by language**, real | 9 French (until 2026-11-28) | **0** on 2026-12-16 | Same formula on the real source |
| **Training-permitted %**, synthetic | v1: 85.0% (51/60) | v2: 80.0% (48/60) | Included ÷ candidates |
| **Training-permitted %**, real public | 75% (9/12) during the approved period | **0%** (0/12): 9 expired, 3 never reviewed | Common Voice 9 + LibriSpeech 3. Evaluation-only sources are not candidates |
| **Training-permitted %**, real platform calls | — | **Not measured** | No production calls in this environment |
| **Leakage count** | Not computed before for platform data | **0** (v1 and v2) | Recordings, conversations or speakers in more than one split |
| Splits, synthetic | v1: 42 / 4 / 5 | v2: 41 / 2 / 5 | Train / validation / test. By group, so not exactly 80/10/10 |
| Revocation effect | 3 samples in v1 | 0 in v2; 1 affected hash found | No other sample changed split |

## 10. Questions and answers

1. **What is a dataset version?** An immutable list of samples, splits, dates and rights with
   its provenance, identified by a hash. Changing one character gives another version.
2. **Does DVC make data legally reusable?** No. DVC stored the expired dataset's records as
   happily as any file; the rights check is what refused them.
3. **Why revocation testing?** Because governance continues after people ask for deletion. The
   test found v1 and refused it, and v2 was built without the three samples.
4. **What did the execution prove?** On PostgreSQL: reviewed calls become a version, a
   withdrawn consent blocks that version and the next one excludes the call. With DVC: deleted
   snapshots come back identical. With real data: expired rights give no dataset.
5. **What failed or remains uncertain?** There is no real trainable dataset today. Identity
   links depend on correct speaker keys: one person under two keys is undetectable. Influence
   on an already trained model is not removed.
6. **Why does the old version still exist after a revocation?** To show which models were
   affected. It contains hashes, not content. It can also be deleted if the request requires
   it, and that evidence is then lost.
7. **Why not refill validation after removals (4 → 2)?** Moving a train sample there would put
   a voice the model already knows in the evaluation set. When held-out sets become too small,
   start a new dataset with a new seed.
8. **Why an explicit date rather than "today"?** Reproducibility: with a hidden clock, the same
   command would give another hash tomorrow. The training gate, however, must use the real day.

## 11. Decisions, risks and handoff

| Decision | Alternative | Reason |
|---|---|---|
| Version metadata, not audio | `dvc add` the audio | Fewer copies to erase; the hash still identifies the recording |
| Synthetic data in the committed pipeline | Real clips | Real rights expired; CI must not need private data |
| Local private store | Cloud remote | No external publication without approval |
| Exclude and count | Reject everything | One withdrawal must not block all training |
| Aggregate registry | Snapshots in PostgreSQL | The browser and API never need sample-level data |

| Risk | Severity | Mitigation / owner |
|---|---|---|
| No permitted training data | High, blocks real training | Owner decides on renewal or provides consented data (user) |
| Expired clips still on disk | Medium | Owner decides: delete or renew (user) |
| Training job skips the gate | High | STEP_34 must call `assert_usable` with today's date and test it (ML) |
| Card does not match its snapshot | Medium | Admin only, append-only; compare the hash when registering a model (ML) |
| Same speaker under two keys | Medium | Reviewers confirm speaker keys (Platform) |
| Local store is unencrypted and not backed up | Medium | Disk encryption and backup before real data (Platform) |

**Next step: STEP_34 — Fine-tune ASR candidate using PyTorch and evaluate**. Needs the owner's
decision on training data and on installing PyTorch.

### Evidence checklist

- [x] Changes executed and grounded in `git diff`.
- [x] Code and every new import explained.
- [x] Tests, numbers and failures logged.
- [x] At least 5 answered questions (8).
- [x] No secrets, PII or unlicensed audio committed.
- [x] Handoff names the next dependency.

## 12. Next-step commands

```sh
python -m ml.datasets build --source <records.json> --name <name> --seed <seed> --as-of <today> \
  --out data/datasets/versions/<name>-v1 --card <card.json>
python -m ml.datasets verify data/datasets/versions/<name>-v1 --today <today> --source <fresh export>
```

## 13. Approved ERP UI design / visual contract verification

| Check | Evidence |
|---|---|
| Route / files | `/workspace/#/models`: `DatasetVersions.tsx`, `learning.css`, `ModelsPage.tsx` |
| Contract: version, permission, language, counts, splits, origin | One column each, plus exclusion reasons |
| Contract: no confidential audio previews | No player, no audio request, no sample name; asserted in the browser |
| Original Gradio vs upgraded | Gradio had no dataset view |
| Palette | White cards, `#F6F6F3` canvas, green `#DFF0D0`/`#1D4A3B` for Current, neutral `#F1F3EE`/`#34463C`, amber `#FFF4E0`/`#6F4513` only for Rights expired. No blue or pink |
| States | Loading, error with retry, empty ("No dataset versions"), hidden for agents |
| Responsive | 1440 / 1024 / 390 px without horizontal overflow (asserted). 1280 px not captured. Rows become labelled cards on mobile |
| Accessibility | 4 axe scans, 0 violations. Caption, scoped headers; status is text, not colour alone |
| Screenshots | [1440](evidence/step33-20261216/datasets-1440.png), [1024](evidence/step33-20261216/datasets-1024.png), [390](evidence/step33-20261216/datasets-390.png), [agent 390](evidence/step33-20261216/datasets-agent-390.png) |
| Automated checks | 3 browser scenarios; 3 new component tests |

## UI Reference Compliance

- **UI-related:** Yes. Compared with `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`.
- **Screenshots:** linked in §13.
- **Matching:** same shell, rounded white cards, neutral canvas, quiet table header, pill chips.
- **Intentional differences:** no chart, because a few versions read better as a table; counts
  are written out instead of shown as bars.
- **Tokens:** as listed in §13.
- **Accessibility:** tables can be scrolled with the keyboard; no screen-reader user study.
- **Remaining gaps:** long rows on mobile; the empty registry panel is tall for supervisors;
  no drill-down, by design.
