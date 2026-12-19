# STEP_41 — Package a reproducible Docker Compose environment

**DONE — PASS WITH LIMITATIONS.** All three done gates are met:

* **`docker compose config` is valid** for the default profile and for `live`, `training` and
  `mlops`.
* **A fresh environment boots.**
  * From empty volumes, `docker compose up --wait` brings PostgreSQL, Redis, the object store,
    the migrations, the API (with the web workspace) and the CPU worker to healthy in
    **16.6 s**.
  * The stack is real: a local admin token works, and an upload becomes a durable job.
* **Persistence and shutdown were tested.** The same job is still there, with the same ID and
  status, after each of these:
  * `restart` (9.1 s);
  * an image upgrade (12.9 s; every application container recreated, migrations a no-op);
  * `down` (2.7 s; volumes kept) followed by `up` (15.7 s).

  Re-sending the upload with the same idempotency key after the restart returned the same job.

Also verified:

* **GPU lease between two real containers on the GPU.** While one holds the GPU, the trainer is
  refused in 3 s with exit code 75 ("GPU busy: held by live"). Once the holder stops, it starts
  normally.
* **The workspace served by the stack** makes 14 requests, all to its own origin: no CDN, no
  failed asset, 0 axe violations at 1280 and 390 px.
* **The existing Ollama was untouched:** it was listening before and after the drill, and the
  stack never published port 11434.

Limitations:

* **The GPU worker image was not built.** It needs about 1.3 GB of CUDA libraries. Its
  configuration is validated, and its lease was tested with the training image instead.
* **Every analysis ends `failed` at summary/QA,** because by default no language model is
  reachable (deliberately, see section 7). Transcription itself ran on CPU inside the stack.
* **MinIO's public quay.io image no longer downloads** (401). The stack uses the locally present
  `bitnamilegacy/minio` 2024-12-18, pinned by digest. A maintained source must be chosen before
  production.

| Field | Value |
|---|---|
| Step / owner | STEP_41, lead Platform. Executed by Claude Code (Opus 5.5) |
| Date | 2026-12-19 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `854e322` (STEP_40) |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | Windows 11, Docker Desktop (Compose v2), RTX 3050 Laptop 4 GB, 16 GB RAM |

## 1. Goal and plain-English explanation

Anyone should be able to start the whole system on one computer, from a clean folder, with one
command, and get the same result every time. Restarts and upgrades must not lose data, and
nothing secret may end up inside an image.

The repository already had pieces of this:

* `compose.local.yml` for the old Gradio app and PostgreSQL;
* `infrastructure/compose/queue.local.yml` for Redis, MinIO and the workers;
* `infrastructure/compose/mlflow.local.yml` for MLflow.

These pieces were never booted together, the API image did not contain the new web workspace,
and nothing stopped training from running on the GPU while live inference was using it.

STEP_41 gives:

* **One `compose.yaml`** with four profiles: default, `live`, `training`, `mlops`.
* **One application image** that holds the API, the workers and the built web workspace.
* **A GPU lease**, so live inference and training refuse to run at the same time.
* **Real readiness checks**, not just "the process is running".
* **Secrets kept outside the images.**
* **A drill** that boots a fresh stack, restarts it, upgrades it, shuts it down and boots it
  again, checking at every stage that the data is still there.

## 2. Upstream vs implementation

| Area | Before (HEAD `854e322`) | After |
|---|---|---|
| Compose | Three separate files (`compose.local.yml` Gradio + PostgreSQL; queue; MLflow), never booted together; the API image had no web workspace | One `compose.yaml`: 12 services, profiles default/`live`/`training`/`mlops`, booted, restarted, upgraded, shut down and booted again in a drill |
| Images | Root `Dockerfile` (Gradio baseline, `requirements.txt`), `Dockerfile.gpu`; no image exists locally | `infrastructure/docker/app.Dockerfile` (Node build + Python runtime, pinned `pyproject.toml` dependencies, web assets inside, user 1000), `gpu-worker.Dockerfile` |
| GPU sharing | Nothing prevented training during live inference | `services/gpu_lease.py`: exclusive lease, second claimant exits 75 before loading a model; tested with processes and with two GPU containers |
| Health | API health checked `/health` (liveness); workers had none | API checks `/ready`; workers check database, Redis and object store with the runtime credentials |
| Secrets | Separate files under `.local/` by hand | `scripts/compose_secrets.py` creates 13 files once (LF only, never overwritten); every credential read through `*_FILE` |
| Identity | Only the preview created users | `scripts/local_identity.py`: idempotent local workspace and three accounts; host-side tokens of at most 60 minutes |
| Build on this computer | — | OneDrive reparse points and antivirus TLS inspection handled without changing either (`stage_build_context.py`, build-time root context) |

`git diff --stat` (tracked files): `.dockerignore` +14, `.env.example` +17, `.gitattributes` +2.
Every other file in section 3 is new.

## 3. Files

| File | Status | Purpose |
|---|---|---|
| `compose.yaml` | New | The stack: 12 services, 4 profiles, secrets, volumes, limits, health checks |
| `infrastructure/docker/app.Dockerfile` | New | Two stages: Node 24 builds the web workspace; Python 3.11 runtime with the pinned `pyproject.toml` dependencies, the code and the built assets; user 1000 |
| `infrastructure/docker/gpu-worker.Dockerfile` | New | App image plus CUDA 12 user-space libraries (`requirements.gpu.txt`) |
| `infrastructure/docker/storage-init.sh` | New | Bucket and least-privilege runtime user (adapted from `infrastructure/compose/bootstrap-storage.sh`) |
| `infrastructure/docker/certs/README.md` | New | Optional build-time interception roots, never copied into the image |
| `services/gpu_lease.py` | New | Exclusive GPU lease (`flock`) wrapping every GPU command |
| `services/workers/health.py` | New | Worker readiness: database, Redis, object store with the runtime credentials |
| `scripts/compose_secrets.py` | New | Creates the secret files once; never overwrites |
| `scripts/local_identity.py` | New | Local workspace and accounts (idempotent); short local tokens |
| `scripts/stage_build_context.py` | New | Copies the tracked files to a plain folder (OneDrive workaround) |
| `scripts/compose_drill.py` | New | Boot, persistence, upgrade, shutdown and footprint drill |
| `tests/deployment/test_compose.py` | New | 37 static checks on `compose.yaml` |
| `tests/deployment/test_gpu_lease.py` | New | 4 lease tests with real processes |
| `tests/frontend/compose_workspace.mjs` | New | Browser check of the workspace served by the stack |
| `.dockerignore` | Changed | Keeps node_modules, builds, docs, tests and local data out of the context |
| `.env.example` | Changed | Compose variables (no secrets) |
| `docs/deployment/LOCAL.md` | New | How to run, upgrade, stop, train; limits; Ollama |

The older `compose.local.yml`, `Dockerfile` and `Dockerfile.gpu` are kept unchanged. They still
describe the original Gradio baseline.

## 4. Code explanation

### 4.1 One image, one origin

```dockerfile
FROM ${NODE_IMAGE} AS web
...
RUN npm run build
FROM ${PYTHON_IMAGE} AS runtime
...
COPY --from=web /repo/apps/web/dist-workspace/ ./apps/web/dist-workspace/
```

The API already serves `apps/web/dist-workspace` at `/workspace` when the folder exists
(`services/api/app.py`). Building the web workspace inside the image means:

* every page and every API call use the same origin and the same configuration;
* no CORS setting is needed;
* no stylesheet, font or script comes from a CDN.

The browser check proves this (section 13). Only `pyproject.toml`'s pinned runtime dependencies
are installed: no test tools, no model.

### 4.2 The GPU lease

```python
descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o666)
...
fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
```

`LOCK_NB` makes the second claimant fail at once instead of waiting. The holder's role, process
ID and start time are written into the file, so the refusal can say who holds the GPU.

The file is created with mode 0666 because the live worker (user 1000) and the trainer may run
as different users. The `gpu-lease-init` one-shot opens up the shared volume (mode 1777) first.

`main` runs the real command as a child process, forwards SIGTERM and SIGINT to it, and returns
the child's exit code. The lease lasts exactly as long as the command.

### 4.3 Readiness instead of liveness

* **API**: the health check calls `/ready`, which runs `init_db` and `SELECT 1` and needs the
  signing key to be configured. `/health` would only say the process is alive.
* **Workers**: `services/workers/health.py` checks PostgreSQL, Redis and the object store, each
  with a 3-second timeout.
* **Object-store probe**: the runtime user may only get and put under `tenants/*` (least
  privilege), so it cannot list the bucket. The probe reads a key that never exists:
  * `NoSuchKey` or `AccessDenied` prove that the store answers and the signature is valid;
  * a wrong key or a missing bucket raise an error.

### 4.4 Order of start-up

1. `postgres` healthy.
2. `migrate` runs `alembic upgrade head`, then `services.api.db.admin`, which creates the
   restricted `project28_app` role.
3. `storage-permissions`, then `object-store` healthy, then `storage-init` creates the bucket
   and the runtime user.
4. `api` and `worker-cpu` start only after both one-shots *completed successfully* and Redis is
   healthy.

`docker compose up --wait` returns when every health check passes.

### 4.5 Secrets

`scripts/compose_secrets.py` writes 13 files to `.local/compose/`. It never overwrites one:
re-running it on an existing stack must not change a database password the volume already uses.

* Database URLs, the queue configuration (Redis password, storage keys, workspace ID) and the
  token public key are mounted as Compose secrets and read through `*_FILE` variables.
* The private signing key never enters a container: `local_identity.py token` runs on the host.

## 5. Imports and dependencies

No new Python or npm package. New images used: `node:24-bookworm-slim` (build stage only),
`python:3.11-slim`, plus the same pinned Redis and MinIO digests as before.

| Import | What it is | Why |
|---|---|---|
| `fcntl` (lease) | Linux file locking from the standard library | Exclusive, crash-safe GPU lease; Linux only, which is why the module refuses to import on Windows |
| `os`, `signal`, `subprocess` (lease) | Standard library | Create the 0666 file, forward stop signals, run the wrapped command |
| `redis`, `boto3`, `botocore` (health) | Already dependencies of the worker | Ping the queue; probe the object store with the runtime credentials |
| `cryptography` RSA (secrets) | Already a dependency (PyJWT[crypto]) | Local token-signing key pair |
| `jwt` (identity) | PyJWT, already a dependency | Sign local RS256 tokens that the API verifies |
| `yaml` (tests) | PyYAML, already installed through LangChain | Read `compose.yaml` in the static tests |

## 6. Concepts

* **Docker Compose profiles.** Services marked with a profile start only when it is named.
  Here: `live` (GPU worker), `training` (trainer), `mlops` (MLflow).
* **NVIDIA runtime.** `deploy.resources.reservations.devices` asks Docker for the GPU. The
  driver comes from the host. The image only adds the CUDA 12 user-space libraries.
* **Health checks.** A command Docker runs repeatedly. `depends_on: condition: service_healthy`
  and `up --wait` use the results.
* **Volumes.** Named volumes (`postgres_data`, `redis_data`, `audio_data`, `gpu_lease`,
  `mlflow_data`) outlive containers. `down` keeps them; only `down -v` deletes them.
* **One-shot services.** `restart: "no"` jobs that must *complete successfully* before the
  services that depend on them start.

## 7. Data, privacy and security

* Every port is bound to `127.0.0.1`.
* Every service drops all capabilities and sets `no-new-privileges`. Postgres gets back only
  the five capabilities its entry point needs to own its data folder and switch user.
* The application containers have a read-only root file system and a size-limited `/tmp`.
* The trainer has no network at all.
* The build context excludes `.local/` (models, keys, datasets), `docs/`, `tests/` and `data/`.
  Staging copies only files git tracks or would track, so ignored data cannot leak into an image.
* The interception root certificate is mounted only while dependencies download.
* The stack does not start, stop or reconfigure any existing Ollama. Its default LLM endpoint is
  unreachable on purpose, so no model is loaded into someone else's Ollama.

## 8. Verification

| Check | Command | Result |
|---|---|---|
| Compose syntax | `docker compose config` (+ `--profile live/training/mlops`) | Valid, 4 of 4 ([exit codes](evidence/step41-20261219/compose-config-profiles.txt)) |
| Compose decisions | `pytest tests/deployment/test_compose.py` | 37 passed |
| GPU lease (processes) | `pytest tests/deployment/test_gpu_lease.py` (Linux) | 4 passed |
| GPU lease (containers, GPU) | holder + `docker compose --profile training run --rm trainer` | Refused with 75 in 3 s, then exit 0 after release ([log](evidence/step41-20261219/gpu-lease-containers.txt)) |
| Image build | `docker compose build api` from a staged context | Built in 259 s (cold, all downloads), 1.53 GB ([log](evidence/step41-20261219/build-app.txt)); the web type check and both Vite builds ran inside |
| Boot / persistence / upgrade / shutdown | `python -m scripts.compose_drill` | Every check true ([JSON](evidence/step41-20261219/compose-drill.json)) |
| Workspace from the stack | `node tests/frontend/compose_workspace.mjs` | 14 same-origin requests, 0 failures, 0 axe violations ([JSON](evidence/step41-20261219/compose-browser.json)) |
| Full backend | `sh .local/backend.sh …` | 758 passed (717 + 41 new deployment tests), 15 skipped; 21 failed + 10 errors, the same environmental ones as STEP_40: `SAME_FAILURES` ([log](evidence/step41-20261219/backend-tests.txt)) |
| Lint and types | ruff, ruff format, mypy (175 files) | Clean |

Problems found and fixed during the drill (each made the boot fail):

1. **OneDrive files.** BuildKit refused OneDrive files ("invalid file request"). Fixed by
   building from a staged copy of the tracked files.
2. **Intercepted HTTPS.** pip could not verify pypi.org (antivirus TLS inspection). Fixed with
   the interception root, mounted only while downloading.
3. **MinIO image gone.** The pinned quay.io MinIO image returns 401. Replaced by the local
   Bitnami MinIO, pinned by digest.
4. **CRLF in the init script.** `storage-init.sh` got Windows line endings ("set: Illegal
   option"). Converted to LF and added `infrastructure/**/*.sh text eol=lf`.
5. **CR inside the passwords.** The secret files had been written with CRLF, so the storage
   password ended in a carriage return ("invalid header field value"). Fixed: files are now
   written LF-only, and the existing ones were cleaned with their values unchanged.

## 9. Analytics

| Metric | Baseline | Actual | Sample / conditions | Formula | Interpretation |
|---|---|---|---|---|---|
| Image size, application | No image (root `Dockerfile` never built here) | 1.53 GB | `docker image ls` | — | Python 3.11 slim + LangGraph, Gradio, faster-whisper, boto3… + web assets. No model inside |
| Image sizes, others | — | PostgreSQL 17 alpine 424 MB, Redis 57.8 MB, MinIO 406 MB, MLflow 1.3 GB, training 12.6 GB | local images | — | Default profile pulls about 2.4 GB in total. The training image is large because of torch + CUDA |
| Build seconds | — | 259 s | One cold build, all downloads, this network | wall clock | Later builds reuse cached layers |
| Boot seconds (fresh) | Not measured | 16.6 s | 1 run, images present, empty volumes | `up --wait` until every health check passes | Includes migrations and bucket set-up |
| Boot seconds (warm) | — | 15.7 s | After `down`, volumes kept | same | Dominated by start periods and health intervals |
| Restart / upgrade / shutdown | — | 9.1 s / 12.9 s / 2.7 s | 1 run each | wall clock | Shutdown is graceful (no errors in the output) |
| Memory footprint | — | API 158 MiB, worker 249 MiB, MinIO 260 MiB, PostgreSQL 46 MiB, Redis 6 MiB (about 720 MiB) | `docker stats` after one job | sum | Far under the limits (5.2 GB in total). The worker grows when a larger Whisper model loads |
| GPU memory | — | Not measured | GPU worker not built | — | Measured in STEP_43 |

## 10. Questions and answers

* **Why separate training profile?** Training can exhaust the GPU during live inference. A
  profile alone does not prevent it, so the lease does: the second GPU service exits with
  code 75 before loading anything.
* **Why health checks?** A running container does not mean the model or the API is ready.
  `/ready` and the worker probe check the real dependencies.
* **Why keep secrets outside the image?** Images must not embed credentials. An image can be
  copied or pushed; a file in `.local/compose/` stays on this computer.
* **Why build the frontend inside the image instead of copying `dist/`?** The image then matches
  the source of a given commit. Copying a host build would ship whatever happened to be in the
  developer's folder.
* **Why is `migrate` a separate one-shot instead of running at API start?** Several API or
  worker replicas would race to migrate. A single job that must succeed first is simpler and
  fails visibly.
* **Why not stop the user's Ollama to free the GPU?** It is not ours. The lease protects our own
  two GPU services from each other. Using an external Ollama is an explicit opt-in.

## 11. Decisions, risks and handoff

* **One image for the API, the workers and the migrations.** One build to verify, and the same
  code everywhere. Compose only changes the command.
* **No nginx.** The API already serves the built workspace on the same origin. One fewer
  service, and no proxy configuration to keep in sync.
* **The old compose files are kept.** They describe the Gradio baseline, which stays as a
  regression reference.
* **Risks:**
  * MinIO image provenance (Bitnami legacy, no future updates).
  * GPU worker image not built here.
  * No TLS on the internal network: every port is on loopback only.
  * The local token issuer is for this computer only. Production must use `OIDC_JWKS_URL`.

### Evidence checklist

- [x] `docker compose config` valid (4 configurations).
- [x] Fresh environment boots (16.6 s, every health check passing).
- [x] Persistence and shutdown tested (restart, upgrade, down/up; job and idempotency kept).
- [x] Training cannot run during live inference (lease, tested on the GPU).
- [x] No secret in images or environment variables (static test + evidence checked).
- [x] Existing Ollama untouched (listening before and after; port 11434 never published).
- [x] Imports explained; no new package.

## 12. Next-step commands

```powershell
.local/venv311/Scripts/python.exe -m scripts.compose_secrets
docker compose up -d --build --wait
docker compose run --rm --no-deps migrate python -m scripts.local_identity bootstrap
.local/venv311/Scripts/python.exe -m scripts.compose_drill --output <file.json>
```

## 13. Approved ERP UI design / visual contract verification

| Check | Evidence |
|---|---|
| Route / files | `http://127.0.0.1:18000/workspace/#/calls`, served by the `api` container from `apps/web/dist-workspace` built in `app.Dockerfile` |
| One configuration | The web workspace, the review UI (`/review-ui/` 200) and the API share one origin and one environment |
| Packaged assets | `index.html`, one JS bundle and one CSS file, all 200. The only external URL in the CSS is the Tailwind licence comment, which is never requested. The browser made 14 requests, all same-origin |
| Truthfulness | "Stored call records" (not the synthetic notice); 0 calls, which is correct because both drill jobs failed without a language model; the empty state says no results differs from an API failure |
| Colours | Green navigation and accents on warm white; no blue or pink |
| Accessibility | 0 axe violations at 1280 and 390 px; no horizontal overflow |
| Screenshots | [1280](evidence/step41-20261219/compose-workspace-1280.png), [390](evidence/step41-20261219/compose-workspace-390.png) |
| Original Gradio | Separate Gradio app on port 7860, not part of this stack |

## UI Reference Compliance

- **UI-related:** Packaging only; the screens are unchanged. Compared with
  `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png` from the container-served build.
- **Matching:** identical to the dev-server rendering checked in earlier steps: light sidebar,
  green active item, rounded white cards.
- **Intentional differences:** none.
- **Remaining gaps:** none visible. The screens show an empty workspace, because no completed
  analysis exists without a language model.
