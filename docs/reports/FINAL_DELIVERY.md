# Final delivery: Project 28

Date: 2026-12-20. Branch `feature/call-intelligence-foundation`. Nothing is pushed and no release is
tagged.

## Verdict

**The platform works as a local research prototype. It is not ready for real customers.**

What blocks real use, most important first:

1. **Darija speech is not understood.** The current model has a 94.3 % word error rate (100 broadcast
   clips, 1,411 words). The best model tested has 53.9 %.
2. **No language model is included.** Without one, an uploaded call ends in a clean error: no
   summary, no QA score, no stored report.
3. **Two high security risks remain open for real-customer use:** names that nothing announces stay in
   transcripts (Patch 2 found 14 of 16 held-out values, on synthetic text only), and stored audio encryption (`AUDIO_ENCRYPTION_KEY_FILE`, Patch 1) is
   opt-in until a key file is provisioned in deployment. Patch 1 closed the Uvicorn access-log
   redaction crash, cross-tenant global-metrics/restore endpoints, missing CSP/X-Frame-Options/
   Permissions-Policy headers, unauthenticated `/openapi.json`, missing `knowledge_*` RLS,
   cascading `DELETE /api/v1/calls/{id}` + `coaching_eval_items` scrubbing, and offline RTL/BiDi.
   Patch 3 verified the full Docker Compose stack live on `pgvector/pgvector:pg17` (pinned by
   digest) with `knowledge_documents`/`knowledge_chunks` `FORCE ROW LEVEL SECURITY` enforced,
   pinned base Docker images and GitHub Actions to commit SHAs, switched CI `pip-audit` to a strict
   failing gate (the 7 packages it flagged were upgraded on 2026-12-23), verified Linux/PG/`pgvector`/Redis/MinIO tests inside `project28-app:0.41.0`, and
   verified the live Dockerized API + Editorial Glass UI (`axe = 0`, 0 console errors).
4. **The live assistant stays silent at a natural speaking pace.** It answered in the demo only
   with 5-second pauses.
5. **Training did not improve recognition.** The fine-tuned model made the same 5 errors in 32 words
   as the current one, so it was rejected.

## Required features: target and actual state

"Works" means demonstrated with evidence in this repository, on synthetic or public data.

| Required | State | What was shown | What is missing |
|---|---|---|---|
| Two-browser call with consent | Works | Two Chrome browsers, consent before joining and before analysis ([demo](../demo/RESULTS.md)) | Real people, real networks: there is no relay server |
| Live transcript | Works in French and English | p95 delay 1.41 s with one stream, 3.00 s with four, synthetic speech | Darija; more than 4 streams on this graphics card |
| Suggestions with sources | Partly | One cited suggestion, visible to the agent only | Nothing suggested at natural pace |
| Historical audio analysis and reports | Partly | Upload, queue, retries, transcription; full path tested with a simulated language model | A real language model |
| Transcript and QA correction | Works | Versioned corrections, two reviewers, disagreement handling | Corrections by real reviewers |
| Cautious emotion output | Experimental, off by default | Macro-F1 0.264 (acted) and 0.448 (media); abstains when unsure | Any validation on real calls |
| Knowledge search | Works | Approved documents only, citations open the passage | A realistic search test: only 12 passages measured |
| Coaching | Works | Plans linked to evidence, supervisor approval required | Use by a real team |
| Model training and decision | Works as a process | Real training run, refused by the rules, rejected on screen | A model that is actually better; enough test data (1,000 words) |
| Switching the model after approval | Partly | Registry, trial, approval and rollback; since Patch 2 the worker, the synchronous route and live calls load the approved version ([how](../mlops/MODEL_DEPLOYMENT.md)) | `shadow` comparison; a converted model approved on real evidence |
| One-command installation | Works | Fresh clone built and checked, see below | Other computers |

## Validation summary

| Check | Result | Evidence |
|---|---|---|
| Backend, standard test container | 765 passed, 21 failed, 10 errors, 15 skipped | [log](../implementation/evidence/step45-20261219/backend-tests.txt) |
| The 31 failures and errors, with their tools or services | **All 31 passed** (see below) | [1](../implementation/evidence/step45-20261219/environment-tests-1.txt), [2](../implementation/evidence/step45-20261219/environment-tests-2.txt), [3](../implementation/evidence/step45-20261219/environment-tests-3.txt) |
| Training tests (PyTorch image) | 24 passed, 2 skipped; the 2 passed in the standard container | [log](../implementation/evidence/step45-20261219/ml-tests.txt) |
| MLflow tests | **Not run at delivery:** the MLflow image lacks `psycopg`. 5 passed in STEP_35 | [log](../implementation/evidence/step45-20261219/mlflow-tests.txt) |
| PowerShell diagnostics | 12 **not run**: they need PowerShell 7 | [log](../implementation/evidence/step45-20261219/backend-tests.txt) |
| Frontend | 90 passed with one process | [log](../implementation/evidence/step45-20261219/frontend-tests.txt) |
| Lint, format, types, API schema, both builds | Clean | [evidence](../implementation/evidence/step45-20261219/) |

**Why 31 tests failed in the standard container:** it has no `git`, no scikit-learn, no Redis and no
object store, and one test demands a specially named database. They were run again with these
present. One, "worker killed then restarted", still failed: from the OneDrive folder the worker took
23–25 s to start and the test allows 15 s. The unchanged test passed 3 times out of 3 with the code
on the container's own disk.

**Frontend tests depend on the machine's load.** On battery with 2.4 GB of free memory, parallel runs
gave 9, 9, 1 and 1 failures (timeouts). I tried a longer limit; it did not help, so I removed it.

## Patch 2 verification (2026-12-22)

| Check | Result |
|---|---|
| Ruff, format, mypy (150 files), secret scan | PASS |
| Host tests that need no service | PASS: 668 passed, 190 skipped because no test database was configured |
| Those skipped tests and their groups, on throwaway PostgreSQL, Redis and object storage | PASS: 495 passed; 4 files skipped (`mlflow`, `torch` and `pyarrow` are not installed) |
| Real tiny and small models in the rebuilt image: installed, canary, deployed, rolled back | PASS: 5 of 5 cases served the version the throwaway ledger named |
| Rebuilt `api` and `worker-cpu`, six services | PASS: all healthy, no error and no `AccessFormatter` line in the logs after the restart |
| Unauthenticated `GET /api/v1/calls` through port 3000 | PASS: 401 with each security header exactly once |
| Hosted language models in the running containers, `LLM_PROVIDER=groq` | PASS: refused with `CloudEgressPolicyError` |
| Live calls with a governed model | PARTIAL: tested with simulated engines, live mode is off in this Docker stack |

The image was built with `PROJECT28_WEB_BUILD_MODE=prebuilt` because the npm registry was unreachable.
The web files used were identical to a fresh build of the current source.

## Installation from a fresh clone

Commit `49d8e5a`, cloned outside OneDrive ([record](../implementation/evidence/step45-20261219/fresh-clone.json)).

* Image built in 305 s with base layers partly cached; five services healthy in 23 s.
* No token gives 401; a valid token gives 200. Six pages opened in Chrome without errors,
  accessibility violations or requests to other sites.
* An upload was accepted (202), then failed after 3 attempts because there is no language model.
  Its record survived a full stop and restart.
* **The written guide was not sufficient at first.** It did not explain the helper Python
  environment or certificates behind an antivirus. The [guide](../deployment/LOCAL.md) is corrected.

The model files were reused from this computer: the guide does not download them.

## Review of the 44 earlier reports

All 44 exist under their required names, and all declare "DONE — PASS WITH LIMITATIONS". None is
blocked. STEP_20 adds "NO-GO" for emotion in production; STEP_18 covers an internal prototype.

| Error found | Correction |
|---|---|
| STEP_38 had been committed empty | Text restored; its figures were reproduced |
| STEP_43 said Darija and Arabic were never measured | October 2026 results published; text corrected |
| STEP_12 had 4 dead links | Repaired |

Some checklists in steps 9, 10, 12–15, 27, 28 and 44 keep unchecked items. They are real gaps or were
closed later in the same report; they were left as written.

## Open items

| Item | Owner | Risk | Evidence | Next action |
|---|---|---|---|---|
| Darija recognition | Project owner, then ML | Main target language unusable | [Section 1b](FINAL_BENCHMARKS.md) | Collect consented calls, at least 1,000 reviewed words, then retest MoulSot on a GPU with 8 GB |
| Language model | Project owner | No report, summary or score | 9 of 9 jobs failed | Choose a local model that fits, or a hosted one after a privacy review (blocked by default since Patch 2) |
| Audio encryption | Platform | Audio readable if the disk is copied | [Threat 12](../security/THREAT_MODEL.md) | Enable encryption in the object store and test a restore |
| Names without context | ML | Some personal data shown to readers | [Threat 15](../security/THREAT_MODEL.md) | Measure on consented calls, then compare a local named-entity model |
| Silent assistant | ML | Main live feature looks broken | [Failed run](../demo/evidence/scenario-a-run1-natural-pacing.json) | Score each sentence alone, on a labelled set |
| Invented text on silence | ML | False transcript lines | [Demo results](../demo/RESULTS.md) | Measure on silent clips, add a no-speech filter |
| **FIXED (2026-12-22):** erasure right missing on a new installation | Platform | None left from this defect. Before the fix, deleting a call and applying retention failed with a permission error | PASS: `tests/integration/test_postgresql_persistence.py`, 18 of 18 on a fresh database | None: `services/api/db/admin.py` now grants the function after it creates the role |
| **FIXED (2026-12-22):** knowledge tables not granted on a new installation | Platform | None left from this defect. Before the fix, the application role had no right on `knowledge_documents` and `knowledge_chunks` | PASS: `test_knowledge_store_works_on_a_fresh_installation` failed before the fix and passes after it; whole file 19 of 19 on a fresh database. The CI workflow now runs this test (see the CI row below) | None: `services/api/db/admin.py` now grants both tables when they exist |
| **FIXED (2026-12-22):** live assistant did not set the tenant | Platform | None left from this defect. Before the fix, the assistant found no policy through the application role; no data leaked | PASS: `test_live_assistant_search_is_scoped_to_its_tenant`, run as `project28_app`, failed before the fix and passes after it; whole file 20 of 20 on a fresh database. Embeddings are simulated and no live call was made. The CI workflow now runs this test | None: `services/streaming/assistant.py` now sets `app.tenant_id` for the search transaction only |
| **FIXED (2026-12-22):** knowledge isolation test in CI | Platform | Nothing is pushed, so the new workflow is NOT TESTED on GitHub. Before the fix, CI connected as a superuser, which bypasses the rule under test | PASS in a local rehearsal of the CI database and test steps: backend step 482 passed, none skipped; `tests/rag/test_store.py` isolation test passed as a `NOSUPERUSER NOBYPASSRLS` role that owns the tables. The same test fails as a superuser | Check the first run on GitHub |
| `shadow` mode not executed | ML | A shadow trial compares nothing | [Model deployment](../mlops/MODEL_DEPLOYMENT.md) | Decide whether its double computing cost is acceptable |
| **FIXED (2026-12-23):** 7 Python packages with known flaws | Platform | None left in the pinned packages: 32 advisories before, 0 after | PASS: strict `pip-audit` on the pins exits 0; all 863 collected tests pass; the rebuilt Python 3.11 image runs healthy. [Versions and output](../security/THREAT_MODEL.md) | None for these packages |
| Pillow flaw without a fix (`CVE-2026-137940`) | Platform | The CI audit job stays red on this one entry. The affected function, `ImageMath`, is not used here | [Dependency upgrade](../security/THREAT_MODEL.md) | Upgrade Pillow when a fixed version is published |
| Old versions in the lock snapshot | Platform | A computer installed from `PROJECT28_REQUIREMENTS.lock.txt` still gets the old packages | [Setup guide](../environment/setup.md) | Regenerate the snapshot from the tested versions |
| GPU worker image | Platform | Unknown build problems | [Step 41](../implementation/STEP_41_package_a_reproducible_docker_compose_environment_REPORT.md) | Build and test it |
| Object store version | Platform | No security updates: a frozen legacy image | `compose.yaml` | Choose a maintained replacement |
| Real identity provider | Platform | Local tokens are for development | [API guide](../api/README.md) | Connect one and test key rotation |
| Upload speed | Platform | About 1 s lost per upload | [Step 43](../implementation/STEP_43_publish_reproducible_technical_and_ml_benchmarks_REPORT.md) | Remove unused imports from the audio check |
| Expired audio on disk | Project owner | Retention date passed on 2026-11-28 | [Limitations](../implementation/CURRENT_LIMITATIONS.md) | Decide: delete or renew the permission |

## Handover

* Start: [README](../../README.md), then [installation](../deployment/LOCAL.md).
* Understand: [architecture](../architecture/overview.md), [API](../api/README.md),
  [database](../database/schema.md), [model and dataset cards](../mlops/MODEL_CARDS.md).
* Operate: [failure runbook](../operations/RUNBOOK.md),
  [security runbook](../security/SECURITY_RUNBOOK.md).
* Check claims: [benchmarks](FINAL_BENCHMARKS.md), [end-to-end results](E2E_RESULTS.md),
  [changelog](../../CHANGELOG.md), [45 step reports](../implementation/PROGRESS.md).
