# STEP_45 — Deliver code, reproducibility and final handover

**DONE — PASS WITH LIMITATIONS.** The three done gates are met:

* **All 45 step documents exist** and state their limits.
* **The clone-to-run instructions work,** after I corrected them. Summaries and QA still need a
  language model, which is not included.
* **Critical gaps are listed** with owner, risk, evidence and next action in
  [FINAL_DELIVERY.md](../reports/FINAL_DELIVERY.md).

| Field | Value |
|---|---|
| Step / owner | STEP_45, lead Both. Executed by Claude Code (Opus 5.5) |
| Date | 2026-12-20 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `49d8e5a` (STEP_44) |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | Windows 11, Docker Desktop, RTX 3050 Laptop 4 GB, 16 GB RAM, on battery |

## 1. Goal and plain-English explanation

**Goal.** Let another person install, check and continue the project without trusting our word.

**Done:** reviewed the 44 reports, ran the tests again, installed a fresh clone, corrected wrong
statements, and wrote the final documents.

**Not done:** no release tag and no push (both need permission); no new live GPU call, alarm test,
backup restore or GPU worker image build.

## 2. Upstream vs implementation

| Area | Upstream `fed4b61` | Now |
|---|---|---|
| Installation | Gradio application | The same, plus one Docker stack checked from a fresh clone |
| Evidence | README claims | Generated benchmarks, 45 reports, test logs |
| Known gaps | Not listed | Listed with owner and next action |

Product code is unchanged in this step, so compatibility is not affected.

## 3. Files

| File | Purpose |
|---|---|
| `docs/reports/FINAL_DELIVERY.md` | Created. Verdict, feature matrix, validation, open items |
| `docs/architecture/overview.md` | Created. Architecture of the delivered system |
| `docs/mlops/MODEL_CARDS.md` | Created. Models and datasets |
| `docs/security/SECURITY_RUNBOOK.md` | Created. What to do in an incident |
| `README.md`, `CHANGELOG.md`, `docs/api/README.md`, `docs/architecture.md` | Updated: current state and links |
| `docs/deployment/LOCAL.md` | Corrected: missing installation steps |
| `ml/evaluation/final_benchmarks.py`, `docs/reports/FINAL_BENCHMARKS.md` | Added the October 2026 results |
| `tests/benchmarks/test_final_statistics.py` | Added a test that the Darija result stays published |

## 4. Code explanation

`historical()` in `final_benchmarks.py` reads three stored October 2026 summaries and keeps their
word and error counts. `historical_lines()` writes them as section 1b. Nothing is typed by hand, and
the section says that the audio has expired, so the runs cannot be repeated.

## 5. Imports and dependencies

No new package. The new test imports `markdown` from the local benchmark module, to check the text
that readers see.

## 6. Concepts

* **Reproducibility.** Someone else gets the same result from the written steps. Example: our guide
  worked for us but failed in a fresh clone, because one environment already existed here.
* **Release engineering.** Building, checking and versioning a deliverable. A tag would mark it
  permanently, so it waits for permission.
* **Licence attribution.** The project keeps the upstream MIT [licence](../../LICENSE). Datasets and
  models have their own terms, listed in their cards.
* **Operational handover.** The next team gets procedures and known risks, not only code.

## 7. Data, privacy and security

* One synthetic recording was uploaded to the temporary stack, which was then deleted.
* No training ran. No expired audio was used. The existing Ollama was not used.
* Two high risks stay open: unencrypted stored audio, and names and addresses in transcripts.

## 8. Verification

| Check | Result |
|---|---|
| Backend, standard container | 765 passed, 21 failed, 10 errors, 15 skipped ([log](evidence/step45-20261219/backend-tests.txt)) |
| The 31 failures and errors, with their tools or services | All passed ([1](evidence/step45-20261219/environment-tests-1.txt), [2](evidence/step45-20261219/environment-tests-2.txt), [3](evidence/step45-20261219/environment-tests-3.txt)) |
| PyTorch tests | 24 passed, 2 skipped ([log](evidence/step45-20261219/ml-tests.txt)) |
| MLflow tests | Not run: `psycopg` is missing from that image |
| PowerShell diagnostics | 12 not run: PowerShell 7 is missing |
| Frontend, `vitest run --maxWorkers=1` | 90 passed ([log](evidence/step45-20261219/frontend-tests.txt)) |
| ruff, format, mypy, API schema, builds | Clean |
| Fresh clone | Built in 305 s, healthy in 23 s ([record](evidence/step45-20261219/fresh-clone.json)) |

Problems found:

1. **The first clone build failed.** Docker refused a certificate stored in OneDrive. The guide now
   says to keep it elsewhere.
2. **One worker test still failed with its services present.** From the OneDrive folder the worker
   needs 23–25 s to start; the test allows 15 s. On the container's disk: 3 passes out of 3.
3. **Frontend tests failed under load** (9, 9, 1 and 1 timeouts in parallel runs). A longer limit did
   not help and was removed.

## 9. Analytics

| Metric | Baseline | Actual | Sample / conditions | Interpretation |
|---|---|---|---|---|
| Steps completed / blocked | 0 / 45 | 45 / 0 | Declared status of each report | All carry limitations |
| Backend tests passed | 758 (STEP_41) | 765, then the other 31 separately | Docker, Python 3.11 | No known product failure |
| Darija word error rate | Whisper Small 99.5 % | 94.3 % | 100 clips, 1,411 words, errors / words | Not usable |
| Fine-tuning effect | 5 errors | 5 errors | 32 French words | No improvement |
| Open high risks | Not measured | 2 | Threat model | Block real customer data |

## 10. Questions and answers

* **Why insist on per-step docs?** They preserve design rationale and make learning and auditing
  possible.
* **What should unresolved items contain?** Owner, risk, evidence and a specific next action.
* **What proves final delivery?** Reproducible setup, demonstrated workflows and measured outcomes.
* **Why test a fresh clone?** The working folder hides missing steps. This one hid three.
* **Why publish 94.3 % errors on Darija?** Darija is the main target. Hiding it would lead someone to
  deploy a system that does not understand its customers.
* **Trade-off: why not raise the test limits until everything passes?** It would hide slow code, and
  here it did not work. Fewer parallel processes fixed the cause.

## 11. Decisions, risks and handoff

Decisions: no tag, no push, October results labelled as not repeatable, old checklists left as
written. Risks and next actions are in [FINAL_DELIVERY.md](../reports/FINAL_DELIVERY.md). The first
two belong to the project owner: consented Darija recordings, and the choice of a language model.

### Evidence checklist

- [x] 45 step documents exist.
- [x] Fresh clone installed and checked.
- [x] Critical gaps listed.
- [ ] MLflow and PowerShell 7 tests at delivery: not run, reasons above.
- [ ] Release tag: waits for permission.

## 12. Next-step commands

```powershell
docker compose up -d --build --wait
```

## 13. Approved ERP UI design / visual contract verification

Compared with `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`. No interface code changed.

* **Guide and tokens:** [design system](../../design/UI_DESIGN_SYSTEM.md). Main colours in the code:
  forest `#1d5b49`, canvas `#f6f6f3`, border `#e4e8e1`, muted text `#56645d`, lime `#9be15d`.
* **Screens:** [fresh-clone overview](evidence/step45-20261219/fresh-clone-overview.png),
  [health](evidence/step45-20261219/fresh-clone-health.png), [demo screens](../demo/evidence/).
* **Accessibility:** 0 axe violations on the six pages of the fresh clone.
* **Before:** [Gradio history](evidence/step07-20261024T201609Z/gradio-history.png), one page without
  accounts. **After:** eleven pages with roles. Gradio is kept.

## UI Reference Compliance

- **UI-related:** Yes (verification only).
- **Matching:** light sidebar, white rounded cards, green actions, neutral canvas.
- **Remaining gaps:** the live page is very long, and empty charts still show an axis.
