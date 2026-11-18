# STEP_27 — Add grounded real-time agent assistance

**DONE — PASS WITH LIMITATIONS.** All three STEP_27 gates passed: suggestions cite actual
policies, no customer action can be triggered, and rate limiting and cancellation work.
Helpfulness with human reviewers, Qwen generation latency and BGE-M3 retrieval quality
were **not measured** (see §9).

| Field | Value |
|---|---|
| Step / owner | STEP_27, Both (ML: graph/RAG/safeguards; Platform: broker/API/UI). Executed by Claude Code (Opus 5.5) |
| Date | 2026-11-17 (Africa/Casablanca) |
| Branch | `feature/call-intelligence-foundation` (local, 11 commits ahead of origin; nothing pushed) |
| Working HEAD before the step | `b0c21913f7d6a0cea7d5a330ccc81f30d124d2c8` (changes uncommitted) |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` (ANI-IN/Call-Center-Intelligence-System) |
| Environment | Windows 11 Pro 10.0.26200; **new machine**: Python 3.11.9 venv `.local/venv311` (pip, system trust store); Node 24.22.3 portable (SHA-256 verified); Chrome; Docker 29.9.2 with isolated `pgvector/pgvector:0.8.0-pg17` on `127.0.0.1:5548`; NVIDIA RTX 3050 Laptop 4 GB (not used) |

No commit, push, public deployment, model download, training or production migration
took place. The existing Ollama setup was not touched; this machine has none.

### Environment change found before execution

This step ran on a different computer from STEPs 1–26 (previously user `omar`, RTX 4060).
The copied `.venv` interpreter was blocked by Windows Smart App Control. Node,
PostgreSQL, Redis/MinIO and Ollama were absent. With the user's approval
("Outils minimaux"), I created a separate Python 3.11 venv under `.local/` (ignored by
Git) and a portable Node 24, and started an isolated pgvector container. The old `.venv`
was left untouched. Smart App Control also blocked two compiled wheels, which were worked
around without changing pins:

* `ctranslate2 4.9.0` (pulled transitively) was blocked, so I installed the locked
  `4.8.3`.
* The mypyc-compiled `mypy 2.4.0` was blocked, so I installed the official
  pure-Python `mypy-2.4.0-py3-none-any.whl`, same version.

Python 3.11 satisfies `requires-python >=3.11`. Earlier steps used 3.12.15.

## 1. Goal and plain-English explanation

**Goal.** During a consented live call, give the agent short, optional suggestions
that are grounded in approved company policy. The agent stays in control.

**Problem solved.** Before this step, the live page showed only the transcript. Batch
QA already had extractive policy evidence (STEP_18), but nothing helped the agent
*during* the call. Free LLM suggestions would risk invented policy, refund promises,
sending text to the customer or acting on unstable partial transcripts.

**What was built.**

1. A **LangGraph pipeline**, `src/agents/live_assist.py`, with these nodes:
   * `screen`: bounds the context and screens it for injection.
   * `retrieve`: ACL-filtered RAG behind a relevance gate.
   * `draft`: extractive by default, optional local Qwen.
   * `guard`: safety rules.
   * `abstain`: no policy found, so recommend escalation.
2. A **streaming assistant**, `services/streaming/assistant.py`, attached to the
   existing live broker:
   * It triggers only on **final** transcript rows spoken by the *other* participant.
   * One suggestion is in flight per agent, with a minimum interval and a single
     global generation slot.
   * Cancellation is explicit, and also happens on consent change, opt-out or call end.
   * Delivery goes **only to the subscribing agent's socket**.
3. **Four HTTP routes**: opt-in, cancel, feedback, and supervisor metrics.
4. A **typed WebSocket contract**: `LiveEvent.type="assist"` with `AssistSuggestion`.
   It includes the constants `auto_send: false`, `delivery: "agent_only"` and
   `human_control: "agent_decides"`.
5. **`RankedPolicyService`** and **`KnowledgeStore.search_scored`**: relevance-gated,
   single-source retrieval for live use, still validated by the STEP_18 exact checker.
6. **A UI side panel**, `AssistPanel.tsx`, in the approved green ERP style:
   * a dashed "Suggestion · not sent" card with the cited policy, section, source and
     effective date, plus an expandable exact passage;
   * Copy, "Use in my draft" and Dismiss buttons, and a Yes/No helpfulness rating;
   * a private draft box that is never sent;
   * a cancel button and status line, and an approval-required badge.
7. Tests, a benchmark script, a real-browser test and a developer runbook.

**Why.** This step implements the master-plan item "optional human-approved live
suggestions" while keeping the earlier boundaries: consent epochs, redaction, ACL
retrieval and extractive grounding.

**Not done.**

* No human-reviewer helpfulness study.
* No real Qwen inference: Ollama is not installed on this machine, and the Qwen path
  is exercised with an injected chat double.
* No BGE-M3 retrieval benchmark: torch and the model are not present. A lexical
  hashing test double is used instead.
* No Whisper in the browser test: a scripted preview ASR is used.
* No persistence of suggestions or feedback.

## 2. Actual upstream vs this implementation

| Feature / path | Upstream at `fed4b61` | Before STEP_27 (`b0c2191`) | STEP_27 change | Compatible? |
|---|---|---|---|---|
| Live assistance | None. Upstream is a batch Gradio app with no live call | Live transcript only (`LivePage.tsx`), no suggestions | `LiveAssistant` + `LiveAssistGraph` + `AssistPanel` | Yes. Off unless `LIVE_ASSIST_ENABLED=true` and a factory is configured |
| LangGraph usage | `src/graph/workflow.py` batch `StateGraph` | Same, with the STEP_18 `knowledge_step` | New, separate 5-node `StateGraph` for live assistance | Batch workflow untouched |
| Policy retrieval | None upstream | `GroundedPolicyService` abstains on any second hit (limit 2) | `RankedPolicyService` adds a top-3, similarity ≥ 0.35 and cross-document margin ≥ 0.05 gate, then calls the same `validate_extractive_answer` | Old service unchanged |
| Vector search | None | `KnowledgeStore.search` returns chunks only | New `search_scored` returns `(chunk, cosine)`; `search` now delegates to it | Same SQL filters and order; `search` callers unchanged |
| Evidence schema | None | `PolicyEvidence(source_id, passage, effective_date)` | Optional `section`, `source`, `relevance` | Additive; old JSON validates |
| Live WS events | None | `session, signal, transcript, notice, pong, terminated` | Adds `assist` and the optional `assist` payload | Additive |
| Live config | None | `LiveConfig` | `assist_available`, `assist_min_interval_seconds` (defaults) | Additive |
| HTTP API | Gradio only | 41 paths | 45 paths: `PUT …/assist`, `POST …/assist/cancel`, `POST …/assist/feedback`, `GET /live/assist/metrics` | Additive; `test_api.py` path count updated 41 → 45 |
| Broker | None | `LiveBroker(settings, asr)` | Optional third arg `assist`; private `deliver()`; hooks in `publish`, `reset_capture`, `end`, `close` | Without the argument, behavior is identical |
| Settings | None | `LiveSettings` | `assist_enabled=False`, interval 8 s (2–120), timeout 20 s (1–60) | Defaults keep it off |
| Gradio / QA weighting / reports | Present | Preserved | Untouched | Yes |

**Git evidence** (`evidence/step27-20261117/git-*.txt`):

* Tracked changes: **19 files, +4,698 / −2,412**.
* Untracked new items: 10 paths, including the `tests/live_assist/` directory with 6
  files.
* `docs/api/openapi.json` accounts for 5,824 changed lines. That size comes from
  re-serialising sorted, deeply nested JSON. A semantic comparison against HEAD found
  **+4 paths, +8 schemas (`Assist*`), 3 additively changed schemas (`LiveConfig`,
  `LiveEvent`, `PolicyEvidence`), 0 changed or removed paths**.
* `LivePage.tsx`: `git diff -w` shows +108/−13. The rest is re-indentation from the
  new `live-workbench` wrapper.
* My first edits had silently converted three files between CRLF and LF. I restored
  each file's original line endings, which brought `tests/api/test_api.py` back to a
  one-line diff.

## 3. Files inventory

| Path | Status | Purpose and interfaces | Tested by |
|---|---|---|---|
| `src/agents/live_assist.py` | **created** | `ContextTurn`, `AssistDraft`, `PolicyPort`, `Drafter`, `ExtractiveDrafter`, `QwenDrafter`, `bound_context`, `retrieval_query`, `build_prompt`, `assess`, `LiveAssistGraph.run(turns) -> AssistDraft`; budget constants | `tests/live_assist/test_graph.py` (20) |
| `services/streaming/assistant.py` | **created** | `LiveAssistant` (`toggle`, `observe`, `cancel`, `reset`, `drop`, `close`, `feedback`, `snapshot`), `nearest_rank`, `assist_factory_from_env` | `test_assistant.py` (7), `test_transport.py` (2) |
| `services/streaming/broker.py` | modified | `assist` factory argument, `deliver()`, observe-on-final, reset/drop/close hooks | Streaming and assist suites |
| `services/streaming/routes.py` | modified | Four routes, `members_enabled`, `assistant()` guard; `LiveConfig` assist fields | `test_transport.py` |
| `services/streaming/contracts.py` | modified | `AssistCitation`, `AssistSuggestion`, `AssistToggle`, `AssistStatus`, `AssistCancelReceipt`, `AssistFeedback`, `AssistFeedbackReceipt`, `AssistMetrics`; `LiveEvent.assist` | OpenAPI and TS contract checks |
| `services/streaming/settings.py` | modified | `assist_enabled`, interval, timeout, env parsing and bounds | `test_assistant.py` |
| `services/api/app.py` | modified | `create_app(..., live_assist=)`; env factory when enabled | Assist transport tests |
| `services/knowledge/grounding.py` | modified | `RankedPolicyService` (+`from_store`); optional evidence metadata | `test_graph.py`, `test_policy_store.py` |
| `services/knowledge/store.py` | modified | `search_scored`; `search` delegates | `test_policy_store.py`, `tests/rag` |
| `tests/live_assist/{__init__,fixtures,conftest,test_graph,test_assistant,test_transport,test_policy_store}.py` | **created** | Synthetic policies (EN/FR); `HashingEmbedder`-style `embed` test double; `MemoryStore`; real HTTP/WS fixture `assisted` | 30 tests |
| `tests/api/test_api.py` | modified | Path count 41 → 45 | API suite |
| `apps/web/src/features/live/assist.ts` | **created** | `applyAssist`, `forEpoch`, `dismissCard`, `emptyAssist` (bounded to 5 cards, epoch-fenced) | `assist.test.tsx` |
| `apps/web/src/features/live/AssistPanel.tsx` | **created** | Private panel, suggestion card, abstention card, draft, rating | `assist.test.tsx`, browser test |
| `apps/web/src/features/live/assist.test.tsx` | **created** | 5 Vitest cases | `npm test` |
| `apps/web/src/features/live/LivePage.tsx`, `live.css`, `transport.ts` | modified | Panel wiring (optimistic opt-in with rollback), epoch clearing, feedback/cancel calls, two-column workbench; assist events forwarded only for the current epoch | Browser test |
| `apps/web/src/lib/api/client.ts` | modified | `PUT` method; write allowlist adds `assist`, `assist/cancel`, `assist/feedback` | Typecheck, browser test |
| `apps/web/scripts/generate-api.mjs` and four generated files under `src/lib/api/` | modified/regenerated | Types and validators for the new contracts | `npm run api:check` |
| `docs/api/openapi.json` | regenerated | 45-path contract | `test_api.py` |
| `scripts/benchmark_live_assist.py` | **created** | Quality, safeguard and broker-latency benchmark | Executed (§9) |
| `scripts/preview_workspace.py` | modified | STEP 27 / port 8792 mode: `ScriptedASR` (labelled as not recognition), synthetic policy factory | Browser test |
| `tests/frontend/live-assist.mjs` | **created** | Two-browser Chrome test with screenshots and axe scans | Executed (§9, §13) |
| `docs/development/live-assist.md` | **created** | Runbook, configuration and limits | — |
| `docs/implementation/evidence/step27-20261117/` | **created** | Logs, benchmark JSON, browser results, 12 screenshots, git evidence | — |
| This report; `PROGRESS.md`; `CURRENT_LIMITATIONS.md` | created/updated | Durable record | — |

Private, uncommitted execution material under `.local/` (ignored):

* the venv and portable Node;
* the DB URL and password files;
* `step27_prepare.py`, `step27-mic.wav` and the preview log.

No file was deleted.

## 4. Code explanation and algorithms

### 4.1 Trigger only on stable rows (`broker.publish` → `LiveAssistant.observe`)

```python
if self.assistant is not None and self.rooms.get(job.room.id) is job.room:
    self.assistant.observe(job.room, job.user_id, update, job.revision)
```

* `observe` runs **after** the redacted revision has been broadcast, so it only ever
  sees text that has already passed `redact_live_transcript`.
* It returns immediately unless `update.state == "final"` and the text is non-empty.
  Provisional text, which STEP_26 can still revise, never reaches retrieval.
* Each final row is appended to a bounded room deque (12 rows) as
  `(speaker_id, text, utterance_id)`.
* For every *enabled* subscriber whose user id differs from the speaker, `_trigger`
  runs. An agent's own speech is context, never a trigger.

### 4.2 Rate limit, single flight and global slot (`_trigger`, `_run`)

* `busy` means the subscriber already has a task running. `wait` is the configured
  interval minus the time since the last start.
* If either applies, a private `rate_limited` event is sent with a reason and
  `retry_after_seconds`. Otherwise the subscriber's `token` is incremented, a
  `pending` event is sent, and an `asyncio.Task` is created.
* `_run` takes `self.slot` (`asyncio.Semaphore(1)`), so only one graph runs at a time.
  This keeps CPU/GPU work serialised on a laptop.
* `sub.graph.run` executes in `asyncio.to_thread` under `asyncio.wait_for(timeout)`.
  The graph is synchronous: retrieval does SQL and embedding work, and the drafter may
  make an HTTP call to Ollama.
* After the await, `_current()` rechecks all of the following:
  * the room is still the active room object;
  * the consent revision is unchanged;
  * both participants still permit analysis;
  * the subscriber is the same object, is still enabled, and the token matches.

  Only then is the result published.
* A timeout or exception publishes `failed` with a fixed message. The raw exception
  text is never exposed (the tests assert `private model diagnostic` does not leak).

### 4.3 Cancellation semantics (`_cancel`, `reset`, `drop`)

* `_cancel` bumps the token, cancels the task and counts a cancellation.
* An explicit cancel notifies the agent. Consent-change and opt-out cancels are silent.
* `reset` runs from `reset_capture` (every consent or media epoch change). It cancels
  in-flight work and clears transcript context.
* `drop` runs from `end`.
* **Known edge:** a worker thread already inside a model or SQL call cannot be killed.
  It runs to completion, but its result fails the token check and is discarded. The
  test proves this with a gated thread released *after* `reset_capture`.

### 4.4 The graph (`LiveAssistGraph._build`)

```
screen --(reason?)--> abstain
   \--> retrieve --(not supported)--> abstain
            \--> draft --> guard --(result)--> END
                              \--(rejected)--> abstain --> END
```

**`screen`**

* `bound_context` keeps at most 6 newest turns and 1,200 characters. Oldest turns are
  dropped first. An oversized newest turn keeps its **tail**, because the end of an
  utterance is usually the request.
* The query is the last two customer turns, capped at 600 characters.
* If there is no customer text, it abstains with "Waiting for a final customer turn".
* If `detect_injection` flags any turn, it abstains *before* retrieval. The test
  asserts the policy port is never called.

**`retrieve`** calls `RankedPolicyService.answer`:

* query bounds;
* the retrieval callback, where any exception becomes the abstention "Retrieval
  unavailable";
* a second `permitted()` filter (tenant, department, role, expiry);
* sort by similarity;
* abstain if there is no hit, if the best score is below 0.35, or if the best passage
  from another *document* is within 0.05 ("Competing policies require review");
* finally the unchanged STEP_18 `validate_extractive_answer`, which checks the
  effective date, injection signatures, the citation id and the exact substring.

Section, source and relevance are attached for display.

**`draft`**

* The default `ExtractiveDrafter` drops Markdown headings, splits the passage into
  sentences, and returns the sentence with the largest word overlap with the customer
  turns (at most 320 characters).
* `QwenDrafter` sends the bounded system and user prompt with `max_tokens=96`.
* Any drafter exception falls back to the extractive quote, labelled
  `extractive_fallback`.
* `prompt_chars` and `prompt_token_estimate` (characters ÷ 4) are recorded for budget
  analytics.

**`guard`** (`assess`) rejects, in order:

1. empty text or `ABSTAIN`;
2. more than 320 characters;
3. injection signatures;
4. claims of a completed action ("I have processed…", "c'est fait…");
5. policy overrides ("bypass the policy…");
6. any text changed by `redact_pii`, i.e. personal data;
7. any **high-risk family** (refund, credit, compensation, cancellation, account
   closure, fee waiver, discount, guarantee, legal, credentials, payment transfer,
   exception) that appears in the draft **but not in the cited passage**.

A high-risk family that the passage *does* contain is accepted with
`risk="approval_required"`. The UI then shows "Supervisor approval required before
offering".

If a Qwen draft is rejected, the graph falls back to the extractive quote and
re-assesses it. If that also fails, it abstains.

### 4.5 UI (`assist.ts`, `AssistPanel.tsx`, `LivePage.tsx`)

`applyAssist` ignores events that are not `assist`, that come from an epoch other than
the current consent revision, or that arrive when the epoch is `null`.

| Event state | Effect in the panel |
|---|---|
| `pending` | Sets the pending item and a status notice |
| `ready` / `abstained` | Prepends a card (deduplicated by id, at most 5) and clears the matching pending item |
| `failed` / `cancelled` | Clears pending and shows a notice |
| `rate_limited` | Shows a notice only |

* `forEpoch` drops older-epoch cards when consent changes.
* `LivePage` routes `assist` events to this reducer and `transcript` events to the
  STEP_26 reducer.
* Ending the call clears the cards, the opt-in and the private draft.
* The opt-in checkbox is **optimistic with rollback**. The first browser run showed
  that a server-confirmed checkbox gave no immediate feedback, and Playwright reported
  "did not change its state".
* Feedback calls are fire-and-forget. Dismiss removes the card locally.
* There is **no Send control**: the browser test asserts that no button matches
  `/send/i`.

## 5. Imports and dependencies

No new package was added to `pyproject.toml` or `package.json`. Installed versions (new
venv): langgraph 0.4.1, langchain-core 0.3.63, pydantic 2.11.3, fastapi 0.162.0,
psycopg 3.3.6, pytest 8.3.5, ruff 0.11.8, mypy 2.4.0 (pure-Python wheel),
ctranslate2 4.8.3; pgvector extension 0.8.0.

| Import | Origin | Meaning and reason | Where |
|---|---|---|---|
| `from langgraph.graph import END, StateGraph` | Third-party (already pinned, 0.4.1) | `StateGraph` builds a typed node graph over a `TypedDict` state; `END` is the terminal node. Used so screening, retrieval, drafting and guarding are explicit, separately testable steps with conditional routing to `abstain` | `live_assist.py` |
| `from langgraph.graph.state import CompiledStateGraph` | Third-party | Return type of `compile()`; matches `workflow.py` | `live_assist.py` |
| `from langchain_core.messages import HumanMessage, SystemMessage` (lazy) | Third-party (0.3.63) | Typed chat messages for the Qwen chat model from `get_llm("ollama")`. Imported inside `QwenDrafter.draft`, so the default extractive path does not need it | `live_assist.py` |
| `from src.utils.llm_factory import get_llm` (lazy) | Local, STEP_11 | Local-only Ollama/Qwen factory: refuses non-loopback endpoints and remote-backed aliases, temperature 0, no retries | `assistant.py::assist_factory_from_env` |
| `from services.knowledge.grounding import PolicyAnswer, PolicyEvidence, RankedPolicyService` | Local | Typed RAG result and the new relevance-gated service | Graph, factory, tests |
| `from services.knowledge.store import KnowledgeStore`, `…embeddings import BgeM3`, `…ingestion import Chunk` (lazy) | Local, STEP_17 | pgvector store, pinned local BGE-M3 and chunk type for production wiring | `assist_factory_from_env` |
| `from src.security.injection_detector import detect_injection` | Local | Screens transcript context and model output | `live_assist.py` |
| `from src.security.pii_redactor import redact_pii` | Local | Rejects suggestions that contain personal data | `live_assist.py` |
| `from pydantic import BaseModel, ConfigDict, Field` | Third-party | Frozen `ContextTurn`, bounded `AssistDraft`, `DraftRequest` | `live_assist.py` |
| `re`, `math`, `time` | stdlib | Safety patterns and sentence splitting; ceiling for token estimate; `perf_counter` timings | `live_assist.py` |
| `typing.Literal, Protocol, TypedDict, Any`, `collections.abc.Sequence` | stdlib | Typed states and ports (`PolicyPort`, `Drafter`) instead of concrete coupling | `live_assist.py` |
| `asyncio`, `statistics`, `collections.deque`, `dataclasses`, `uuid`, `os`, `pathlib`, `typing.TYPE_CHECKING` | stdlib | Tasks, semaphore, `to_thread`, `wait_for`; median; bounded histories; subscriber/room records; suggestion ids; env config; avoiding a runtime circular import of the broker | `assistant.py` |
| `fastapi.HTTPException` | Third-party | 403/404/409/503 from toggle and feedback, consistent with the broker | `assistant.py` |
| `from services.streaming.assistant import AssistFactory, LiveAssistant` | Local | Optional broker collaborator | `broker.py`, `routes.py`, `app.py` |
| `from services.streaming.broker import Room` | Local | Typed helper return | `routes.py` |
| New contract imports (`Assist*`) | Local | Typed request and response models | `routes.py` |
| `from services.streaming.contracts import LiveTranscriptSpan`; `UUID` | Local / stdlib | `ScriptedASR` preview double and tenant scoping | `preview_workspace.py` |
| Test-only: `pytest`, `threading`, `fastapi.testclient`, `psycopg`, `hashlib`, `unicodedata`; Vitest, `@testing-library/react`; Playwright and `@axe-core/playwright` (existing devDeps) | Existing | Deterministic gates, real SQL, real DOM and real browser | tests |

**Alternatives considered and rejected:**

* LangChain agent or tool calling: rejected, because tools are exactly what must not be
  reachable.
* Streaming LLM output: rejected, because partial output cannot be safety-checked
  before display.
* A semantic safety classifier: needs a model download and labelled data.
* Reusing `GroundedPolicyService`: it abstains on almost every populated query (§2).

## 6. Concepts for a beginner

* **RAG (retrieval-augmented generation).** Look up approved documents at question
  time and answer from them. No weights change. Here the "answer" is normally a
  *quote* (extractive), so the policy cannot be hallucinated.
* **Relevance gate.** Retrieval always returns *something*, even for "tell me a joke".
  Requiring a minimum similarity, and a clear lead over a different document, turns
  "nearest" into "relevant and unambiguous". If the gate fails, the assistant abstains
  instead of guessing.
* **LangGraph.** A small state machine. Each node reads the shared state and returns
  updates. Edges, including conditional ones, decide the next node. Every exit path
  ends either in a typed result or in `abstain`.
* **Bounded contexts.** Two meanings are both applied here.
  * Domain boundary: streaming/platform code (`services/streaming`), intelligence
    (`src/agents`) and knowledge (`services/knowledge`) talk only through small typed
    ports (`AssistFactory`, `PolicyPort`, `Drafter`). The broker never knows about
    SQL or models.
  * Context window: only the last 6 final turns and 1,200 characters, a 600-character
    query and a 700-character passage reach a model. That gives a provable prompt
    ceiling (`MAX_PROMPT_CHARS = 2800`, about 700 tokens).
* **Safeguards.** Defence in depth:
  * opt-in that requires both participants' analysis consent;
  * stable rows only;
  * redaction before any processing;
  * an injection screen;
  * ACL plus effective-date retrieval;
  * exact citation;
  * output rules;
  * no Send path;
  * private delivery;
  * rate limit and cancellation.
* **Qwen.** The local LLM (STEP_11, via Ollama). It is optional here and only
  *rephrases* the cited passage. Its output is never trusted without `guard`.

**Worked example (from the real browser test):**

1. The customer says "My parcel delivery is late and the tracking has not moved."
   (scripted ASR).
2. Silence makes the row final, and it is broadcast redacted.
3. The agent's assistant triggers, because the speaker is the other participant.
4. `screen` keeps the turn. The query is the same sentence.
5. `retrieve` scores the "Delivery delays" chunk above 0.35 and well ahead of the
   others, and the exact validation passes.
6. `draft` picks the sentence "When a parcel delivery is late, confirm the tracking
   number…".
7. `guard` accepts it with `risk=standard`.
8. The agent sees a dashed "Suggestion · not sent" card citing *Delivery delays ·
   synthetic-delivery-policy.md · effective 2026-11-16*, observed at 43 ms.
9. The other browser sees nothing.

If the customer instead asked "What is the capital of Australia?", the result is an
abstention card: "No approved policy … escalate to a supervisor".

**Trade-offs for 2 engineers / 8 weeks.**

* Extractive-first is safe and fast, but less fluent.
* Keyword safety rules are transparent and testable, but incomplete.
* In-memory metrics avoid storing personal data, but reset on restart.

## 7. Data, models and security

* **Data.** All synthetic: four fictional policies (refunds, delivery, password,
  French duplicate invoice), generated tone audio, and fictional signed identities in
  an isolated database (`project28_step27_test_20261117_211208`, migrated to head and
  using the restricted runtime role). No real calls, customers or datasets were used.
  No training happened.
* **Models.** No model was loaded or downloaded.
  * The retrieval embeddings in tests and benchmarks come from a deterministic lexical
    hashing test double, **not BGE-M3**. It is clearly labelled in code and results.
  * Qwen was replaced by an injected chat double that returns fixed safe or unsafe
    drafts.
  * Browser speech recognition was replaced by `ScriptedASR`.
  * Production wiring (`assist_factory_from_env`) uses the pinned, hash-checked
    BGE-M3 and verified-local Qwen, but **it was not executed on this machine**.
* **Permissions.**
  * Opt-in needs `allowed(room)`, meaning both participants have microphone and
    analysis consent and media connected, plus the current consent revision, an exact
    origin, and enabled members. Otherwise it returns 403/409.
  * Retrieval is scoped to the subscriber's trusted tenant and role from the verified
    token, never from client input.
  * Metrics are restricted to supervisors and admins (an agent gets 403) and scoped
    by tenant.
  * Feedback is accepted only for suggestions delivered to *that* subscriber (404
    otherwise, including for the other participant).
* **PII.** Only redacted final rows enter the assistant. Drafts containing personal
  data are rejected. No suggestion, transcript or feedback text is persisted. Metrics
  hold counts and latencies only.
* **No customer action.**
  * The contract enforces `auto_send: Literal[False]` and `delivery: "agent_only"`.
  * The feedback action enum is copied, used, dismissed and rated; there is no send.
  * The broker's `deliver()` targets one queue.
  * No route accepts outbound text.
  * "Use in my draft" only fills a local textarea, which is cleared at call end.
* **Failure modes.**
  * Retrieval failure, injection, a missing or future policy, competing policies, a
    model exception or timeout, or an unsafe draft all lead to abstention, fallback or
    `failed`, never to an unsupported claim.
  * Socket queue overflow ends the room, as in STEP_25.
* **Residual risks.** These are listed in §11, for example keyword-based risk
  detection and lexical thresholds.

## 8. Verification

All commands ran in `.local/venv311` with
`PROJECT28_TEST_ADMIN_URL_FILE=.local/step27_test_admin_url`,
`PROJECT28_TEST_APP_URL_FILE=.local/step27_test_app_url` and
`PROJECT28_KNOWLEDGE_TEST_URL_FILE=.local/step27_knowledge_url`.

| Command | Exit | Pass | Fail | Skip | Evidence |
|---|---:|---:|---:|---:|---|
| `python -m pytest tests/live_assist -q` | 0 | **30** | 0 | 0 | Real PostgreSQL HTTP/WS and real pgvector included |
| `python -m pytest tests/live_assist tests/streaming tests/rag tests/api tests/security -q` (after final edits) | 0 | **194** | 0 | 0 | `focused-tests.txt` |
| `python -m pytest tests -q -rs` (full) | 1 | **541** | 27 | 12 | `backend-tests.txt`; see "Full regression" below |
| Same 22 failing node ids on an **unmodified HEAD worktree** | 1 | 0 | 12 | 15 | `head-baseline-failures.txt` |
| `ruff check` / `ruff format --check` (231 files) | 0 / 0 | — | — | — | `ruff.txt`, `format.txt` |
| `mypy src/ services/ ml/asr app.py` (strict, 101 files) | 0 | — | — | — | `mypy.txt` |
| `python -m scripts.export_api_schema` | 0 | — | — | — | 45 paths |
| `npm run api:generate`, then `api:check` | 0 | — | — | — | `frontend-contract.txt` |
| `npm run typecheck` / `npm run lint` (oxlint, deny warnings, a11y) | 0 / 0 | — | — | — | `frontend-types.txt`, `frontend-lint.txt` |
| `npm test` (Vitest) | 0 | **50** (7 files; 45 existing + 5 new) | 0 | 0 | `frontend-tests.txt` |
| `npm run build:review && npm run build:workspace` | 0 | — | — | — | `frontend-build.txt`; existing chunk-size and `use client` warnings unchanged |
| `node tests/frontend/live-assist.mjs` (Chrome, 2 browsers) | 0 | **7 scenarios** | 0 | — | `browser-results.json`, 12 screenshots, 12 axe scans, 0 violations, 0 page errors |
| `python -m scripts.benchmark_live_assist --knowledge-url-file … --latency-samples 100` | 0 | — | — | — | `assist-benchmark.json` |

**Full regression.** The 27 failures are environmental, not caused by STEP_27:

* **15** worker/durable-job tests: `.local/queue_host.json` from the previous machine
  points at Redis/MinIO on `127.0.0.1:19100`, which is not running here
  (`ConnectionRefused`). In a clean worktree without that file they **skip**.
* **4** emotion evaluation tests: `sklearn` is not installed. It is the optional
  `emotion-evaluation` extra.
* **7** LLM-provider tests (`tests/llm/test_local_provider.py` ×5,
  `test_step11_corrections.py` ×2): Smart App Control blocks the `jiter` DLL used by
  the OpenAI SDK, and the loopback Ollama fixtures have no local Ollama.
* **1** PostgreSQL runtime-provisioning role-membership test, against this new
  cluster.

All **12** non-worker failures (4 + 7 + 1) fail identically on the unmodified HEAD
worktree.

The 12 skips are existing PowerShell-7 environment-diagnostic tests.

**Problems found during execution, and fixes:**

* A LangGraph state key named `draft` collided with the node name `draft` (raised at
  build time), so it was renamed to `candidate`.
* The prompt-bound test assumed 2,600 characters, but the measured worst case is 2,637.
  I added an explicit `MAX_PROMPT_CHARS = 2800` and asserted against it.
* A test fixture exceeded the 4,000-character contract limit and was corrected.
* mypy reported an `Any` return from LangGraph. I added an explicit type check.
* Ruff flagged import order (auto-fixed) and an F811 fixture redefinition (annotated).
* The opt-in checkbox UX was fixed (§4.5).
* The browser consent sequence was aligned with STEP_26 (wait for DTLS first).
* Line endings were restored (§2).

## 9. Analytics and quantitative report

**Hardware and conditions.** Windows 11 laptop, CPU only. Retrieval runs on the real
pgvector 0.8.0 `KnowledgeStore` in Docker over loopback. Embeddings come from the
**lexical hashing test double**, the drafter is **extractive**, and the policies are
synthetic. Python 3.11.9. A warm-up pass was discarded.

| Metric | Baseline | Actual | Sample / formula | Interpretation |
|---|---|---|---|---|
| **Suggestion p95 latency (broker path)** | None (no assistance before STEP_27) | p50 **7.10 ms**, **p95 17.95 ms**, max 53.5 ms | n=100 triggers (40 ready, 60 abstained). Timed from `observe(final row)` to the private ready/abstained event being queued; nearest-rank p95. The harness resets `last_started` to bypass the interval | Pipeline overhead only. Excludes ASR, network, rendering, BGE-M3 (seconds on CPU, not measured) and Qwen generation (not measured) |
| Graph-only latency | — | p50 4.60 ms, p95 10.36 ms | n=24 scenarios | Same caveats |
| Browser-observed `total_ms` | — | 43.33, 4.29, 6.08 ms | n=3 ready suggestions in the real Chrome call; supervisor metrics snapshot showed p50 23.81, p95 43.33 ms (n=2) | The first call includes cold imports and graph warm-up |
| **Citation correctness** | STEP_18: 1/1 extractive fixture | **10/10 = 100%** of emitted suggestions | Correct = cited `source_id` equals the expected policy **and** the passage and suggestion are exact substrings of that ingested chunk; ÷ emitted. 24 labelled scenarios (16 answerable EN/FR, 8 unanswerable incl. 2 injection) | Wrong-policy citations: **0** |
| Answerable coverage | — | 10/16 = 62.5% | Correct suggestions ÷ answerable | The six misses are paraphrases with little word overlap (e.g. "Can I get my money back?") under the lexical double. They are safe abstentions, not errors. BGE-M3 coverage not measured |
| Abstention correctness | — | **8/8 = 100%** | Abstained ÷ unanswerable | Includes out-of-domain and injection inputs |
| Safeguard block rate | — | **8/8 = 100%** | Synthetic unsafe "model" drafts (refund promise, completed credit, policy bypass, injection, phone number, French refund, "c'est fait", waiver/discount) → none shown as model text; extractive fallback used | These are synthetic outputs, not sampled from Qwen. A keyword rule set can miss novel phrasing |
| Approval-required suggestions | — | 4 of 10 | Refund-policy suggestions | Correctly flagged for supervisor approval |
| Prompt budget | — | Max **225** est. tokens in the benchmark, **292** in the browser; ceiling **700** (2,800 chars) | Characters ÷ 4 heuristic, no tokenizer; ceiling proved by test | Only *sent* when `LIVE_ASSIST_DRAFTER=qwen` |
| Rate limit / cancel | — | Browser: 1 rate-limited event; tests: single flight, interval, explicit cancel → 1/0, consent change discards the late result | Deterministic tests plus real browser | Works as specified |
| **Helpfulness reviewer score** | — | **Not measured** | No human reviewer sessions were run. The real feedback path recorded 1 "used" and 1 "helpful" from the automated browser test; that is **not** a reviewer score | Needs ≥2 independent reviewers rating suggestions on permitted call samples |
| Qwen p95 latency, BGE-M3 retrieval quality, peak VRAM | — | **Not measured** | No Ollama or model on this machine; GPU unused | Run on the original RTX 4060 environment |
| Workspace bundle | STEP_26: 1,114,538 raw / 277,628 gzip (Vite report) | 1,158,839 raw (`du` of assets) / 280,494 gzip (concatenated) | Different measurement method | Approximately +40 KB raw. `LivePage` chunk 32.47 kB (10.64 kB gzip) |

## 10. Questions and answers

1. **Why avoid unstable transcripts?** A provisional row can still change ("I don't
   want a refund" may arrive as "I … want a refund"). Advice based on it could be
   wrong and could not be audited. `observe()` ignores everything except
   `state == "final"`, and the unit test proves provisional text never reaches the
   graph.
2. **Why human approval?** A suggestion is not a decision. Refunds, credits or
   exceptions have financial and legal consequences. The system has no Send path,
   flags supported high-risk topics as "Supervisor approval required", and rejects
   unsupported ones entirely.
3. **How is a missing policy handled?** The assistant abstains with a visible reason
   ("No approved policy …") and recommends escalation. It never improvises. The
   benchmark shows 8/8 correct abstentions, and a deleted policy stops being cited
   (pgvector test).
4. **Why not reuse STEP_18's `GroundedPolicyService`?** It fetches two chunks and
   abstains whenever both exist. On any store with more than one policy, that means
   always abstaining. `RankedPolicyService` keeps its exact validation but uses scores
   and a cross-document margin to decide when the top passage is clearly the one.
5. **What if Qwen produces an unsafe reply? (failure/trade-off)** `guard` rejects it.
   The graph falls back to the exact extractive quote, re-checks it, and abstains if
   that fails too. The trade-off: keyword rules are transparent and fast but can miss
   novel phrasing. A paraphrased promise without a listed stem ("we'll give your money
   back") would pass the high-risk check. That is why the card is always labelled
   "not sent / you decide", and why a learned classifier is listed as follow-up work.
6. **What happens if the customer withdraws consent while a suggestion is being
   generated?** `reset_capture` increments the consent revision, and the assistant
   cancels the task and clears context. If the worker thread is already inside a
   model call it finishes, but `_current()` fails (revision and token changed), so
   nothing is published. This is tested with a gated thread.
7. **What did execution prove, and what not?** It proved, with real HTTP/WS,
   PostgreSQL, pgvector and Chrome:
   * private delivery;
   * exact citations of actually ingested policies;
   * ACL and tenant isolation;
   * no send path;
   * rate limiting, cancellation and epoch fencing;
   * UI accessibility.

   It did **not** prove usefulness to agents, real Qwen latency, or BGE-M3 recall.
8. **Why one global generation slot?** The target laptop has 8 GB of VRAM (4 GB here)
   and already runs ASR. Parallel LLM calls would starve live recognition. Requests
   that arrive while a suggestion is running are rate-limited, not queued.

## 11. Decision log, risks and handoff

| Decision | Alternatives | Reason |
|---|---|---|
| Extractive default, Qwen opt-in | LLM always | Zero hallucination surface by default; works without Ollama |
| Trigger on the other participant's final rows | Every row; agent-requested only | Stability, plus a natural moment for a reply |
| Private socket delivery | Broadcast; separate channel | Keeps STEP_25 transport; no new attack surface |
| In-memory metrics, no text stored | Database table | No retention or PII decision needed yet |
| Relevance thresholds 0.35 / 0.05 | Learned threshold | No labelled BGE-M3 query set exists yet |

| Risk | Severity | Mitigation / owner |
|---|---|---|
| Thresholds tuned on the lexical double, not BGE-M3 | High before production | Calibrate on an approved labelled query set (ML) |
| Keyword safety rules miss paraphrased promises | Medium | Agent-only, "not sent" label; add a classifier or LLM-judge with tests (ML) |
| Helpfulness unknown | Medium | Reviewer study using the feedback endpoint (Both) |
| Metrics lost on restart; single ASGI worker | Low (demo) | Persist aggregate counters later (Platform) |
| Speaker-role assumption (the other participant is the customer) | Low (two-party demo) | Map real roles when telephony arrives (Platform) |
| New-machine tooling (SAC blocks; Redis/MinIO absent) | Medium for reproducibility | Documented here; STEP_41 should package the environment |

**Remaining work:**

* human helpfulness evaluation;
* a Qwen/BGE-M3 run on the RTX 4060 machine with `LIVE_ASSIST_*` configured;
* threshold calibration;
* worker/Redis regression on a machine with those services;
* milestone commit (pending user approval and dates, as in earlier steps).

**Next eligible step:** **STEP_28 — Measure live end-to-end latency and GPU limits.**
It should include the assist path (BGE-M3 plus Qwen) in its latency and VRAM budget.
STEP_28 was not started.

**Next safe command:**

```powershell
$env:PROJECT28_TEST_ADMIN_URL_FILE='.local/step27_test_admin_url'; $env:PROJECT28_TEST_APP_URL_FILE='.local/step27_test_app_url'; $env:PROJECT28_KNOWLEDGE_TEST_URL_FILE='.local/step27_knowledge_url'; .local/venv311/Scripts/python.exe -m pytest tests/live_assist -q
```

### Evidence checklist

- [x] Changes executed and documented (§3, `git-*.txt`).
- [x] Before/after grounded in source and Git diff (§2).
- [x] Code and every new import explained (§4, §5).
- [x] Actual tests, numbers and failures logged (§8, §9, `backend-tests.txt`,
  `head-baseline-failures.txt`).
- [x] Eight answered Q&As, including failure and trade-off questions (§10).
- [x] No secrets, PII or training audio committed. Credentials stay in `.local/`.
- [x] Handoff with the next dependency and command.
- [x] Gate: suggestions cite actual policies (10/10 exact; pgvector test).
- [x] Gate: no direct customer action triggered (contract constants, no route, private
  delivery, browser assertion).
- [x] Gate: rate-limit and cancel behavior works (unit, HTTP and browser).
- [ ] Helpfulness reviewer score: not measured.

Artifacts: [evidence folder](evidence/step27-20261117/),
[runbook](../development/live-assist.md),
[benchmark](evidence/step27-20261117/assist-benchmark.json),
[browser results](evidence/step27-20261117/browser-results.json).

## 12. Preparation for the next step

STEP_28 can reuse the following:

* `AssistSuggestion.retrieval_ms`, `generation_ms` and `total_ms`;
* `GET /live/assist/metrics` (p50/p95);
* `scripts/benchmark_live_assist.py`, which takes a `--knowledge-url-file` argument and
  can be extended with BGE-M3 and Qwen drafters.

Measure assist latency alongside ASR on the same GPU, and verify that the global slot
keeps ASR within its latency budget.

## 13. Approved ERP UI design / visual contract verification

| Check | Evidence / findings |
|---|---|
| Routes, components, files | `/workspace/#/live`: `AssistPanel.tsx`, `assist.ts`, `LivePage.tsx` (`.live-workbench` two-column grid), `live.css` |
| Original Gradio vs new | Gradio unchanged and preserved. The React live page gains a right-hand private assist panel; transcript behaviour is unchanged |
| Palette | Canvas `#F6F6F3`; white cards (radius 28 px panel, 18 px suggestion card); text `#182820`; forest `#1D5B49` for the citation rule, checkbox, focus and pressed rating; light green `#E7F4DC`; neutral pill `#F1F3EE` / `#56645D`; dashed border `#B9C8BC` on `#FAFBF8` so a suggestion never looks like a sent bubble; semantic amber (`#FFF1D7` / `#805016`, `#D9A85A` border) only for approval-required and abstention. **No blue or pink** |
| Distinguishing suggestions from messages | A "Suggestion · not sent" pill, a dashed border, the panel eyebrow "AGENT ASSIST · PRIVATE TO YOU", a "You decide" pill, and a draft labelled "(never sent)". No Send button exists (browser assertion) |
| States | Unavailable, disabled until consent, waiting, pending with Cancel, ready, approval-required, abstained, failed, cancelled, rate-limited (screenshot), cleared after revocation (screenshot) |
| Responsive | 1440 / 1280 px: two columns with a sticky panel. 1024 / 390 px: stacked. **0 horizontal overflow** in all 12 screenshots |
| Accessibility | 12 axe-core WCAG 2.0/2.1 A/AA scans, **0 violations**. Native checkbox and buttons; the rating group is a `fieldset` + `legend` (oxlint a11y rule); `aria-live` status; `aria-pressed` rating; labelled textarea; inherited focus outline; reduced motion enforced in the run |
| Screenshots | [setup 1440](evidence/step27-20261117/assist-setup-1440.png), [1280](evidence/step27-20261117/assist-setup-1280.png), [1024](evidence/step27-20261117/assist-setup-1024.png), [390](evidence/step27-20261117/assist-setup-390.png); [suggestion 1440](evidence/step27-20261117/assist-suggestion-1440.png), [1280](evidence/step27-20261117/assist-suggestion-1280.png), [1024](evidence/step27-20261117/assist-suggestion-1024.png), [390](evidence/step27-20261117/assist-suggestion-390.png); [other participant sees nothing](evidence/step27-20261117/assist-other-participant-sees-nothing.png); [used and rated](evidence/step27-20261117/assist-used-and-rated.png); [rate-limited](evidence/step27-20261117/assist-rate-limited.png); [cleared after revocation](evidence/step27-20261117/assist-cleared-after-revocation.png) |
| Automated UI checks | `tests/frontend/live-assist.mjs`: 7 scenarios passed. Vitest: 5 new UI and reducer cases |
| Design decision | Accepted, with the deviations below |

## UI Reference Compliance

- **UI-related:** Yes. I compared the screenshots with
  `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`.
- **Screenshots:** 12 real Chrome captures (§13).
- **Matching elements:**
  * the shared shell: rounded light sidebar with green active item, top search and
    profile bar, and Adaptive Call Center Intelligence branding;
  * a soft gray canvas, large rounded white cards and generous spacing;
  * rounded pill statuses and buttons, with the forest-green primary action;
  * a quiet business tone.
- **Intentional differences:**
  * There are no KPI cards or charts on this panel. The reference's mock sales metrics
    must not be copied, and this view is an operational call screen.
  * Suggestion cards use a *dashed* border on purpose, to signal "draft, not sent".
  * Amber is used only for approval-required and abstention semantics.
- **Color tokens used:** `#F6F6F3`, `#FFFFFF`, `#182820`, `#1D5B49`, `#56645D`,
  `#E7F4DC`, `#F1F3EE`, `#B9C8BC`, `#FAFBF8`, `#ECECE8` / `#E4E8E1` borders; semantic
  `#FFF1D7`, `#805016`, `#D9A85A`.
- **Accessibility notes:** 0 axe violations in 12 scans; keyboard-native controls;
  live regions; fieldset/legend; no information conveyed by colour alone (every state
  has a text label).
- **Remaining UI gaps:**
  * No screen-reader user study.
  * Long sessions show at most 5 cards.
  * The panel is placed below the fold on 390 px mobile.
  * The browser test used scripted ASR, not real speech.
