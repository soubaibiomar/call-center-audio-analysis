# Experiment tracking and model registry

MLflow 3.17.2 runs locally and stores training runs, scores and model files. The platform
database stores a verified pointer to them. **Registering a model never deploys it.**

## What is recorded

| Fact | Where | Why |
|---|---|---|
| Dataset name and hash | tag | Which recordings (through `DATA_LINEAGE.md`) |
| Settings and their hash | parameters, tag | Same settings, same run |
| Training source hash and Git commit | tags | Same code. The source hash also covers uncommitted changes |
| Base model and revision | tag | Starting point |
| Library versions, device | tags | Environment |
| WER and CER, both models, every language slice | metrics | Comparison |
| Training and validation loss | metrics, step = epoch | Learning curve; step 0 is before training |
| Run and evaluation receipts, model files | artifacts | Evidence and the model itself |

No transcript, audio or sample name is sent to MLflow.

## Start

Create the two private files once. They stay in the git-ignored `.local/mlflow/`.

* `secret_key`: a random value of at least 32 characters.
* `basic_auth.ini`:

```ini
[mlflow]
default_permission = NO_PERMISSIONS
database_uri = sqlite:////data/basic_auth.db
admin_username = <name>
admin_password = <long random value>
```

Build the image (the official one lacks Flask-WTF, needed for logins; see the Dockerfile), then:

```sh
docker compose -f infrastructure/compose/mlflow.local.yml up -d
docker compose -f infrastructure/compose/mlflow.local.yml stop     # keeps the data
```

The server listens on `127.0.0.1:15500` only. Every page and API call needs the login, except
`/health`. Changing `admin_password` in the file later does not change an existing account: use
MLflow's own password API.

**Before any use beyond this computer:** HTTPS in front, one account per person, and
PostgreSQL instead of SQLite.

## Register a run

```sh
python -m ml.registry.tracking --run run.json --evaluation evaluation.json \
  --model <model directory> --commit <git commit> --out entry.json
python -m scripts.record_training_run --database-url-file <file> --tenant <id> --user <id> \
  --run run.json --evaluation evaluation.json --registry-entry entry.json
```

The first command refuses: a run and evaluation that do not match, weights with another hash,
file formats that can run code when loaded, and a model already logged. After the upload, it
downloads the weights again, hashes them, and only then sets the `candidate` alias.

## Backup

The Docker volume `project28-mlops_mlflow_data` holds the database, accounts and model files. It
has no automatic backup. See `docs/operations/RUNBOOK.md` once STEP_40 has published it.
