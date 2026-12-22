# Local deployment with Docker Compose

Status: STEP_41, updated 2026-12-22. One file, [`compose.yaml`](../../compose.yaml) (project
`call-center-analysis`), runs the whole system on one computer. Everything listens on `127.0.0.1`
only. Named volumes (`postgres_data`, `redis_data`, `audio_data`) remain pinned to the existing
`project28-stack_*` volumes by default so upgrading from the earlier stack name preserves all data.

## What runs

| Service | Image | Profile | Purpose | Health check |
|---|---|---|---|---|
| `postgres` | `pgvector/pgvector:pg17` (pinned digest) | default | Calls, reviews, audit, model registry, `pgvector` knowledge store (row-level security) | `pg_isready` |
| `redis` | `redis` (pinned digest) | default | Job queue, append-only file on a volume | `PING` with the password |
| `object-store` | MinIO (pinned digest) | default | Uploaded audio, private bucket | `/minio/health/live` |
| `storage-permissions`, `storage-init` | MinIO | default, one-shot | Volume ownership; bucket and a runtime user limited to get/put under `tenants/*` | — |
| `migrate` | `project28-app` | default, one-shot | `alembic upgrade head`, then the restricted `project28_app` database role | — |
| `api` | `project28-app` | default | FastAPI backend on `127.0.0.1:8000` (also keeps `/workspace/` and `/review-ui/` mounts for direct backend testing) | `GET /ready` (database and keys, not only "process alive") |
| `frontend` | `call-center-analysis-frontend` (unprivileged Nginx, pinned digest) | default | Dedicated hardened UI container on `127.0.0.1:3000`: serves `/workspace/` and `/review-ui/` (Editorial Glass UI) and reverse-proxies `/api/`, `/health`, `/ready`, and live WebSockets to `api:8000` | `GET /healthz` |
| `worker-cpu` | `project28-app` | default | Durable analysis jobs on CPU | `python -m services.workers.health` (database, Redis, object store) |
| `worker-gpu` | `project28-gpu-worker` | `live` | Same worker on the GPU, holding the GPU lease | same |
| `trainer` | `project28-training-runner:py311` | `training` | GPU training, no network, refused while `live` holds the GPU | — |
| `mlflow` | `project28-mlflow:3.17.2` | `mlops` | Experiment tracking with login | `/health` |

### Why live inference and training never share the GPU

Compose profiles only decide what *may* start. Nothing stops someone from running
`--profile live` and `--profile training` together on a 4–8 GB card, so both GPU services
start through [`services/gpu_lease.py`](../../services/gpu_lease.py):

* Each one takes an exclusive, non-blocking `flock` on `/run/project28-gpu/lease`, in a volume
  they share.
* The second one prints `GPU busy: held by live …` and exits with code 75 before loading any
  model.
* The kernel releases the lock if the holder crashes, so a stale lease is impossible.

## First start

You need Windows with Docker Desktop, Git and Python 3.11. Clone outside OneDrive, because Docker
on Windows can refuse to read OneDrive files.

1. Create the small Python environment used by the helper scripts:

   ```powershell
   py -3.11 -m venv .local/venv311
   ```

   ```powershell
   .local/venv311/Scripts/python.exe -m pip install "PyJWT[crypto]==2.15.1"
   ```

   If an antivirus inspects HTTPS, `pip` reports `CERTIFICATE_VERIFY_FAILED`. Add
   `--use-feature=truststore` to use the Windows certificate store.

2. Create the secrets (random passwords, a local token-signing key pair, the workspace ID).
   Existing files are never overwritten:

   ```powershell
   .local/venv311/Scripts/python.exe -m scripts.compose_secrets
   ```

3. Put CTranslate2 Whisper models in `.local/models/` (for example
   `faster-whisper-tiny`), or set `PROJECT28_MODELS_DIR`. They are mounted read-only and no
   model is downloaded.

4. Build and start:

   ```powershell
   docker compose up -d --build --wait
   ```

   **OneDrive folders.** BuildKit on Windows can refuse OneDrive files ("invalid file request").
   Build from a staged copy of the tracked files instead:

   ```powershell
   .local/venv311/Scripts/python.exe -m scripts.stage_build_context C:\project28-build
   ```

   ```powershell
   $env:PROJECT28_BUILD_CONTEXT = "C:\project28-build"; docker compose build
   ```

   **Intercepted HTTPS** (antivirus web shield). Put the interception root (PEM `*.crt`) in a
   folder **outside OneDrive** and set `$env:PROJECT28_EXTRA_CA_DIR` to it. It is mounted only while dependencies
   download.

5. Create the three local accounts (admin, supervisor, agent) in the workspace. This is
   idempotent:

   ```powershell
   docker compose run --rm --no-deps migrate python -m scripts.local_identity bootstrap
   ```

6. Get a token (at most 60 minutes), then open http://127.0.0.1:3000/ (redirects to
   `/workspace/`) or http://127.0.0.1:3000/review-ui/ and paste it. (If enabling opt-in live
   calling with `LIVE_ENABLED=true`, include `http://127.0.0.1:3000` in `LIVE_ALLOWED_ORIGINS`.)

   ```powershell
   .local/venv311/Scripts/python.exe -m scripts.local_identity token --role admin
   ```

## Everyday commands

| Action | Command | Data |
|---|---|---|
| Stop | `docker compose stop` | kept |
| Stop and remove containers | `docker compose down` | kept (named volumes stay) |
| Start again | `docker compose up -d --wait` | kept |
| Upgrade | rebuild with a new `PROJECT28_VERSION`, then `docker compose up -d --wait` | kept; `migrate` re-runs and is a no-op when already at head |
| Live GPU worker | `docker compose --profile live up -d --wait` | — |
| Training | `docker compose --profile training run --rm trainer -m services.gpu_lease training -- python -m ml.training.train_asr <args>` | writes under the repository |
| Remove **everything including data** | `docker compose down -v` | **deleted** |

## Language model and an existing Ollama

The stack never starts, stops or reconfigures an Ollama: there is no `ollama` service and port
11434 is not published.

By default `OLLAMA_BASE_URL` points at the container's own loopback, which is unreachable. Full
analyses then end `failed` at the summary step, a bounded error (see
[RUNBOOK F5](../operations/RUNBOOK.md)).

To use an Ollama that already runs on this computer, opt in through `.env`:

```
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://host.docker.internal:11434/v1
OLLAMA_MODEL=<a model that is already pulled>
```

Then recreate the two services that read it. Startup and health checks never depend on Ollama:

```powershell
docker compose up -d --wait api worker-cpu
```

### Hosted models are blocked by default

With `LLM_PROVIDER` set to `openai`, `gemini` or `groq`, an analysis stops with
`cloud_egress_blocked` before any connection is opened. Two settings must both be `true`:
`ALLOW_CLOUD_LLM_EGRESS` (default `false`) and `REQUIRE_PII_REDACTION_FOR_CLOUD_LLM` (default
`true`). Every message is then redacted before it is sent.

`compose.yaml` passes neither setting nor any hosted API key, so **the Docker stack cannot use a
hosted model as shipped**, whatever `.env` says. Redaction misses some names (see
[threat 15](../security/THREAT_MODEL.md)): do a privacy review before you change this.

## Resource limits

| Service | Memory | CPUs |
|---|---|---|
| `postgres` | 512 MB | 1 |
| `redis` | 192 MB | 0.5 |
| `object-store` | 512 MB | 1 |
| `api` | 1 GB | 1 |
| `frontend` | 128 MB | 0.5 |
| `worker-cpu` | 3 GB | 2 |
| `worker-gpu` | 4 GB, 1 GPU | 2 |
| `trainer` | 8 GB, 1 GPU | — |
| `mlflow` | 1.5 GB | — |

The default profile fits in about 5.2 GB.

Every service drops all Linux capabilities and sets `no-new-privileges`. Postgres gets back
only the five capabilities its entry point needs. The application containers have a read-only
root file system with a size-limited `/tmp`.

## Secrets

The secret files are in `.local/compose/` (git-ignored) and are mounted under `/run/secrets/`.
Configuration reads them through `*_FILE` variables. No image and no environment variable
contains a password, key or token: `tests/deployment/test_compose.py` checks this.

## Verified

See the STEP_41 report: `docker compose config` is valid for every profile, and a fresh boot,
restart, upgrade and down/up keep data, with timings and memory measured.
