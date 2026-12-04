# Linux backend test runner

Use this when the Windows host cannot import compiled Python dependencies. For example,
Smart App Control in enforcement mode blocked the unsigned `xxhash` extension (pulled in by
LangGraph) on 2026-12-04. Nothing on the host is weakened: the suite simply runs in a Linux
container against the same isolated PostgreSQL test database.

## Build

The build context is a small scratch directory, never the repository, which holds models
and private files under `.local/`:

```powershell
New-Item -ItemType Directory -Force .local/testrunner-ctx/certs
Copy-Item pyproject.toml, infrastructure/test-runner/Dockerfile .local/testrunner-ctx/
# Only if HTTPS is intercepted (e.g. antivirus TLS scanning): export that root as PEM
# into .local/testrunner-ctx/certs/<name>.crt. Leave certs/ empty otherwise.
docker build -t project28-test-runner:py311 .local/testrunner-ctx
```

## Run

Database URL files must reach the host from inside the container. Use copies that replace
`127.0.0.1` with `host.docker.internal`:

```powershell
docker run --rm -v "${PWD}:/work" `
  -e PROJECT28_TEST_ADMIN_URL_FILE=.local/step29_test_admin_url.docker `
  -e PROJECT28_TEST_APP_URL_FILE=.local/step29_test_app_url.docker `
  project28-test-runner:py311 tests/analytics -q
```

The entrypoint is `python -m pytest -p no:cacheprovider`; pass any pytest arguments. The source
is bind-mounted, so the container always tests the current working tree.

## Known gaps

The image has no `git`: the Debian mirrors were unreachable through this network's web
filter on 2026-12-04. The repository-fingerprint and dataset-CLI tests that shell out to
`git` therefore error in the container. They do not depend on the code under test there and
run on hosts with `git`. Worker tests need Redis and MinIO, and emotion evaluation tests need
the optional `scikit-learn` extra; neither is provided by this image.
