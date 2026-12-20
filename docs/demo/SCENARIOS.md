# Demo scenarios (STEP_44)

Two scripted scenarios run against the real API and web workspace on one computer. They are
**not** production proof: the speech is synthetic, the participants are test identities driven by
a script, and no language model runs here.

## Environment

| Item | Value |
|---|---|
| Workspace | Preview step 44 on `http://127.0.0.1:8814`: real API and web workspace, isolated PostgreSQL test database, container `project28-training-runner:py311` with the GPU |
| Speech recognition | faster-whisper small, local copy, CUDA, French pinned, RTX 3050 Laptop GPU (4 GB) |
| Policies | Synthetic STEP_27 fixtures, with a lexical test double for retrieval (not the production embedding model) |
| Language model | None. Summary and QA stages fail with a retryable error |
| Seeded at start-up | Three synthetic call records; the recorded result of the real STEP_34 training run, its registry entry and serving check; the current model as champion. Written to the database by the preview start-up code, before the scenario |

The preview launcher used here (`.local/preview_gpu.sh`) is git-ignored. Its content is in the
STEP_44 report, so the run can be repeated.

## Scenario A: live French call with cited assistance

1. Agent and customer open **Live monitoring** in two separate Chrome contexts.
2. The agent invites the customer. Each ticks their own microphone consent before joining;
   WebRTC connects them.
3. Each separately allows local analysis. Audio is analysed only when both allow it.
4. The agent opts in to private suggestions.
5. Synthetic French speech is fed as the microphone of **both** participants (a Chrome limit of
   this setup). Whisper writes final rows for both.
6. When the customer's last two turns match a policy, only the agent sees a suggestion citing
   **"Facture en double" (`synthetic-facturation-policy.md`)**, marked "not sent".
7. The script reads the measured latency with a supervisor token, then ends the call.

```powershell
node tests/demo/scenario_a.mjs
```

The default recording has 5 s pauses. With the natural 1.4 s pauses of the STEP_28 recording the
assistant gives no suggestion; see [RESULTS.md](RESULTS.md). To repeat that run, set
`PROJECT28_DEMO_AUDIO=.local/step28-speech-fr.wav`.

**Darija is not covered.** There is no local Darija voice, and the recorded Darija clips passed
their retention date (2026-11-28). Darija was measured earlier, outside the demo: the current
model has a 94.3 % word error rate ([benchmarks, section 1b](../reports/FINAL_BENCHMARKS.md)).

## Scenario B: upload, correction, dataset, experiment, decision

**This is not one unbroken chain.** Two links are missing here, and the demo does not hide them:

* the uploaded call cannot be corrected, because without a language model the API stores nothing;
* the new dataset is not what the model was trained on. The training run is the one from STEP_34.

Steps:

1. **Upload.** An agent uploads a French recording. The API answers `502 analysis_failed`
   (`retryable: true`) and stores no call.
2. **Correction,** on the three **seeded** calls: an administrator enrols each call, a supervisor
   edits the first row and confirms the roles, the supervisor submits, the administrator approves.
3. **Permission.** Training permission is recorded for each call.
4. **Snapshot.** The permitted records are exported, a frozen `demo-calls` version is built, and
   its card is registered: refused for an agent (403), accepted for the administrator.
5. **Experiment.** The recorded STEP_34 run is shown next to its baseline on the same frozen test.
6. **Decision.** The administrator evaluates the candidate, tries to approve it, is refused by the
   gates (409), and rejects it. The current model stays in use.

```powershell
docker exec project28-preview44 python -m scripts.demo_scenario_b --base http://127.0.0.1:8814 --context .local/step44-ui-context.json --audio .local/step28-speech-fr.wav --out docs/demo/evidence/scenario-b.json
```

```powershell
node tests/demo/demo_screens.mjs
```

**What the script stands in for.** No person listened to anything. The API requires a reviewer to
attest that they listened; the script sends that attestation, a placeholder edit ("corrected by
supervisor") and placeholder audio hashes for the seeded calls. This proves that the workflow and
its permissions work. It does not prove that the labels are good, and `demo-calls` must never be
used for training.

## Rules

* No manual database edit during a scenario: every step is an HTTP request or a browser action.
* A candidate is activated only if it passes every gate.
* Evidence keeps hashes, identifiers, statuses and timings, never tokens. Scenario A also keeps the
  recognised text, because the speech is synthetic.
