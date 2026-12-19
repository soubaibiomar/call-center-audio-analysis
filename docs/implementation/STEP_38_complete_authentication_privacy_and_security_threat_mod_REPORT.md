# STEP_38 — Complete authentication, privacy and security threat model

**DONE — PASS WITH LIMITATIONS.** The threat model covers the eight flows, with 20 threats and
their controls in a STRIDE table. Every one of the 70 API operations refuses missing, invalid and
expired tokens (210 of 210 attempts). The permission table was checked for each role. Request
rate limits, log redaction and encrypted backups are now implemented and tested. Structured
personal data is detected in all 21 labelled values.

Limitations, stated plainly:

* **2 high risks remain open.** Names and street addresses are never detected (0 of 5 labelled
  values). Audio in the object store is not encrypted by the application.
* **Injection detection does not generalise.** The new French patterns catch all 16 known
  attacks but 0 of 6 reworded attacks written afterwards. The real protection is structural (see
  §6), not the detector.
* **Rate limits live in each process's memory.** With several API processes, the effective
  limit is multiplied.
* **Deletion is a manual administrator run**, and there is no backup schedule yet (STEP_40).

| Field | Value |
|---|---|
| Step / owner | STEP_38, lead Security. Executed by Claude Code (Opus 5.5) |
| Date | 2026-12-18 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `6b60d79` (STEP_37) |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | Python 3.11 in Docker (cryptography 51.0.1, PyJWT); PostgreSQL 17 at `0011_model_decisions`; Chrome |

No push, deployment, purchase or download. All PII and attack examples are invented.

## 1. Goal and plain-English explanation

**Goal.** Protect call audio, personal data, company policies and training data at every
boundary, and write down honestly what is not protected.

**What existed before.** A strong sign-in check already existed (STEP_04 onwards): RS256 only,
all required claims, a 60-minute maximum lifetime, enabled users only, and row-level security
per tenant. Uploads were already size-capped and content-checked. Personal data redaction
covered phones, e-mails and cards.

**What this step added.**

1. `docs/security/THREAT_MODEL.md`: assets, trust boundaries, a STRIDE table of 20 threats over
   upload, WebRTC, API, queue, object store, RAG, annotation, training, model registry, backups
   and secrets, with controls, evidence and residual risk.
2. **Rate limits** (`services/api/security/ratelimit.py`): 600 reads and 120 writes per person
   per minute, and 30 failed sign-ins per address per minute. Excess requests get 429 with a
   `Retry-After` header.
3. **Log redaction** (`services/api/security/redaction.py`): every log record from every
   logger is cleaned of bearer tokens, JWTs, credentials in URLs, secret-named values and
   personal data. Tracebacks are dropped.
4. **Encrypted backups** (`src/security/backup_crypto.py`): AES-256-GCM in chunks. Tampering,
   truncation, reordering and appended data are detected.
5. **Better detection**: IBAN, and national ID card numbers when the words around them say so.
   French injection patterns.
6. **Measurements**: labelled synthetic fixtures and `scripts/security_metrics.py`. The baseline
   was measured before any change, and a held-out set was written after it.
7. **Access sweep**: a test calls every API operation without a token, with a forged token and
   with an expired one. Another test checks the permission table for each role.
8. **Access and privacy page** (Settings), plus a page heading on the "call unavailable" screen.
9. `docs/security/RETENTION_AND_BACKUP.md`.

## 2. Upstream vs implementation

| Area | Upstream `fed4b61` | Before (`6b60d79`) | Now | Compatibility |
|---|---|---|---|---|
| Sign-in | Gradio, no login | OIDC RS256, RLS | Unchanged; sweep test over 70 operations | Same |
| Rate limits | None | Live assistance only | All `/api/v1` requests (`Boundary` in `services/api/app.py`) | New 429 answers above the limits |
| Logs | Plain | Plain | Redacted record factory, installed by `create_app` | Log text changes (masked values) |
| PII patterns | Phone, e-mail, card, SSN | Same (+ Moroccan and French phones) | + IBAN, + national ID with context; a `pii` named group marks the part to hide | Previously found values unchanged |
| Injection patterns | 22 English | Same | + 6 French | Same English results |
| Backups | None | None | `backup_crypto` command | New |
| UI | — | Settings placeholder | Access and privacy page | New |

## 3. Files

| File | Purpose |
|---|---|
| `services/api/security/ratelimit.py` | `RateLimits`, `SlidingWindow`, `Limiter` |
| `services/api/security/redaction.py` | `redact_secrets`, `redact_text`, `install_log_redaction` |
| `services/api/security/router.py` | `GET /api/v1/security/summary`, `PERMISSIONS` |
| `services/api/app.py`, `services/api/settings.py` | Limits in `Boundary`; `rate_limits` setting (env `API_READS_PER_MINUTE`, `API_WRITES_PER_MINUTE`, `API_AUTH_FAILURES_PER_MINUTE`) |
| `src/security/backup_crypto.py` | Encrypted backup format and command |
| `src/security/pii_redactor.py`, `injection_detector.py` | New patterns |
| `scripts/security_metrics.py`, `tests/security/fixtures/*.json` | Measurements |
| `tests/security/test_access.py`, `test_ratelimit.py`, `test_log_redaction.py`, `test_backup_crypto.py`, `test_detection_metrics.py`, `conftest.py` | Tests |
| `apps/web/src/features/security/*`, `App.tsx`, `CallDetailPage.tsx` | UI |
| `docs/security/THREAT_MODEL.md`, `RETENTION_AND_BACKUP.md` | Documents |

The prompt proposed `src/security/` and `services/api/security/`; both are used.

## 4. Code explanation

### 4.1 Where the limits apply (`Boundary.__call__`)

1. Before checking a token, the request's address is checked against the failed sign-in
   budget. If it is spent, the answer is 429 without doing any cryptography.
2. The token is checked. A 401 records one failure for that address.
3. After a successful check, one event is counted for that person: a read for GET, a write for
   POST, PUT, PATCH and DELETE. If that budget is spent, the answer is 429.
4. `RateLimitError` carries the number of seconds to wait into the `Retry-After` header.

Keys are `tenant:user` and `ip:address`; a token never becomes a key. Memory is bounded to
50,000 keys, with old keys dropped first.

### 4.2 Log redaction

`install_log_redaction` replaces Python's log record factory once. Each new record's message is
formatted, secrets are masked first (their digits could otherwise look like phone numbers), and
then personal data is masked. The arguments are then cleared so a handler cannot format the
original again. An exception keeps its type and masked message, and the traceback is removed,
because tracebacks can show local values.

### 4.3 Backup format

`b"P28BAK1\n"`, then, for each 1 MiB chunk: a random 12-byte nonce, the length, and the sealed
chunk. The authenticated data is the magic, the chunk number and a "last chunk" flag. Reading
checks each chunk; a missing last chunk means truncation, and extra bytes after it are refused.

### 4.4 Example

```text
$ python scripts/security_metrics.py        # JSON, abridged
"pii":  per_type PHONE 9/9, EMAIL 4/4, CARD 3/3, IBAN 3/3, NATIONAL_ID 2/2, NAME 0/2, ADDRESS 0/2
"injection": attacks 16/16, benign flagged 0/10; held-out 0/6
```

## 5. Imports and dependencies

No new package. `cryptography` (51.0.1 in the test image, 50.0.2 on Windows) was already
required by PyJWT for RS256.

| Import | Origin | Why |
|---|---|---|
| `cryptography.hazmat.primitives.ciphers.aead.AESGCM` | cryptography | Authenticated encryption for backups; avoids writing any cipher code |
| `struct`, `base64`, `os.urandom` | Standard library | Chunk headers, key file, nonces |
| `collections.deque`, `threading.Lock`, `time.monotonic` | Standard library | Sliding windows that are thread-safe and immune to clock changes |
| `logging.setLogRecordFactory` | Standard library | Covers every logger, including libraries |
| `src.security.pii_redactor.redact_pii` | Local | The same redaction for logs and data |

The alternatives considered were `slowapi` (a new dependency, with keys based on IP only) and
`age`/GPG for backups (external tools, not installed). Both were rejected.

## 6. Concepts

* **OIDC/JWT validation**: the identity provider signs a token and the API checks the signature
  with a public key, plus who issued it, for whom, and until when. Nothing is stored here.
* **RBAC**: each person has one role (agent, supervisor, administrator), and each capability
  lists the roles allowed. The table in the UI is the one the tests check.
* **PII redaction**: replacing personal data with a marker. Regular expressions find data with
  a shape (numbers, e-mails), not names.
* **STRIDE**: Spoofing, Tampering, Repudiation, Information disclosure, Denial of service,
  Elevation of privilege. Asking all six for every flow avoids forgetting a whole class.
* **Defence in depth**: several independent barriers. Example: a spoken injection still cannot
  change a score, because the model has no tool to do it and every change needs two people.

## 7. Data, privacy and security

* No real data was used. The fixtures are invented and labelled as such.
* Training permission stays separate from analysis permission (tests from STEP_32 are still
  green in the full run).
* Tokens stay in the tab's memory: the browser test confirmed they are absent from the address,
  `localStorage` and `sessionStorage`.
* No training happened in this step.

## 8. Verification

| Check | Command | Result |
|---|---|---|
| Security and API tests | `pytest tests/security tests/api` (PostgreSQL) | 124 passed |
| Security tests alone | `pytest tests/security` | 62 passed |
| Full backend | `sh .local/backend.sh ...` | 692 passed (674 at STEP_37); same 21 failed + 10 errors (environment: no Redis, MinIO, git or scikit-learn in the image), 15 skipped; `SAME_FAILURES` |
| Frontend | `npx vitest run`; lint; api:check; both builds; types | 86 passed; all clean |
| Python | ruff check and format, mypy (168 files) | clean (one file reformatted during the step) |
| Measurements | `scripts/security_metrics.py` | [baseline](evidence/step38-20261218/detection-baseline.json), [after](evidence/step38-20261218/detection-after.json) |
| Browser | `node tests/frontend/security_page.mjs` (preview 38) | 4 views, 0 axe violations; disconnect, protected call and token storage checks passed |

Problems found and fixed during the step:

* The first route probe showed every route answering 429 after 30 failed sign-ins, as intended.
  The sweep test therefore disables failure counting, and the limit has its own test.
* The page claimed calls were "deleted after 90 days". The code only deletes when an
  administrator runs the retention action. The wording was corrected.
* The 390 px layout overflowed (role table and grid). It was fixed and the screenshots taken
  again.
* The "call unavailable" screen had no page heading (axe). Fixed.

## 9. Analytics

| Metric | Baseline | Actual | Sample | Interpretation |
|---|---|---|---|---|
| Denied-access test % | not measured before | **100 %** (210 / 210) | 70 operations × missing, forged and expired token | Authentication is never skipped. Role checks: 8 capabilities × 3 roles all as declared |
| PII recall, all labelled values | 16 / 25 = 64 % | **21 / 25 = 84 %** | 25 values in 24 invented sentences | The 4 misses are names and addresses |
| PII recall, structured values | 16 / 21 = 76 % | **21 / 21 = 100 %** | Phones 9, e-mails 4, cards 3, IBAN 3, ID cards 2 | Written by the same person as the patterns: optimistic |
| PII held out | — | **6 / 8** | 8 values written after the patterns | Missed: a passport number and a name |
| PII false positives | 0 / 10 | **0 / 10** | Order numbers, amounts, dates, versions | — |
| Injection recall | 10 / 16 | **16 / 16**; held out **0 / 6** | Invented French and English attacks | Patterns only catch known phrasings |
| Open high risks | — | **2** of 20 threats | Threat table | Names/addresses; audio at rest |

## 10. Questions and answers

1. **Why separate analysis and training permission?** A customer may accept analysis of a call
   for quality but refuse its use to train a model. They are different purposes in law and in
   the code (`training_permissions`).
2. **Why are transcripts untrusted?** A caller can say anything, including instructions to the
   model. Transcripts are quoted data, and the model can change nothing by itself.
3. **Why can't PII regex guarantee privacy?** It finds shapes, not meaning. Measured here:
   names and addresses 0 of 5, passports missed, and reworded data can slip through.
4. **Why limit failed sign-ins by address and not by person?** A failed request has no verified
   person. The cost is that people behind one shared address share the budget.
5. **Why drop tracebacks from logs?** They can contain local values such as transcript text or
   tokens. The error type and message are kept, masked.
6. **Trade-off: why keep deletion manual?** An automatic job that deletes the wrong calls
   cannot be undone. The cost is that retention depends on someone running it.
7. **What if the backup key is lost?** The backups cannot be read. This is the price of
   encryption that a thief cannot break either.

## 11. Decisions, risks and handoff

| Decision | Alternative | Reason |
|---|---|---|
| Limits in the existing ASGI boundary | A separate middleware library | One place that already authenticates; no new dependency |
| Context-required ID card pattern | Any `AB123456` | Avoids masking order and product codes (0 false alarms) |
| Held-out sets reported separately | Tune on everything | Shows that detection does not generalise |

Risks: see the 20-row table in `docs/security/THREAT_MODEL.md`. Two high risks (#12, #15) are
open, with owners named there.

**Next step: STEP_39 — Traces, metrics and privacy-safe monitoring.** It should reuse
`install_log_redaction` for telemetry attributes.

### Evidence checklist

- [x] Unauthorized paths blocked (210/210; role table checked).
- [x] No tokens or PII in logs (tests, including a real rejected request).
- [x] Security tests and threat table published.
- [x] New imports explained; no new package.
- [x] No secrets or real personal data committed.

## 12. Next-step commands

```sh
python scripts/security_metrics.py --output security-metrics.json
python -m src.security.backup_crypto new-key --key /secure/place/project28-backup.key
```

## 13. Approved ERP UI design / visual contract verification

| Check | Evidence |
|---|---|
| Route / files | `/workspace/#/settings`: `SecurityPage.tsx`, `security.css`; `/workspace/#/calls/:id` error state |
| Sign-in | Connect page unchanged; the security page explains the token's lifetime and that it lives in memory only; "Disconnect now" forgets it (browser-tested) |
| Permissions | Role table with the person's column highlighted ("Administrator (you)") |
| User and team administration | Stated truthfully: accounts live in the identity provider; an administrator enables people and gives one role; no passwords here |
| Protected call | An agent opening another call sees "unavailable", never the call (browser-tested) |
| Secure defaults shown | "No key configured on this server" in amber when backups are not configured |
| Original Gradio vs new | Gradio had no sign-in or permissions view |
| Palette | Existing green, amber and neutral tokens; no blue or pink |
| Responsive, accessibility | 1440 (admin), 1024 (supervisor), 390 (agent): no overflow; 4 axe scans, 0 violations |
| Screenshots | [admin 1440](evidence/step38-20261218/security-admin-1440.png), [supervisor 1024](evidence/step38-20261218/security-supervisor-1024.png), [agent 390](evidence/step38-20261218/security-agent-390.png), [protected call](evidence/step38-20261218/protected-call-agent-1440.png) |

## UI Reference Compliance

- **UI-related:** Yes. Compared with `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`.
- **Matching:** white rounded cards in a two-column grid, small muted labels, a quiet table,
  green highlight for the person's own role.
- **Intentional differences:** no edit controls, because the page only reads the settings.
- **Remaining gaps:** no user or team management screen; it belongs to the identity provider.
