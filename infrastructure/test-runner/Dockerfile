# Linux test runner for the backend suite (STEP_29).
#
# Why: on Windows hosts with Smart App Control in enforcement mode, unsigned Python
# extension DLLs (for example xxhash, required by LangGraph) can be blocked, which stops the
# application from importing. A Linux container is not subject to that control, and nothing
# on the host has to be weakened.
#
# Build context: a small directory holding pyproject.toml and a certs/ folder (may be empty)
# with extra PEM roots, e.g. an antivirus TLS-inspection root. See
# infrastructure/test-runner/README.md. Source code is bind-mounted at run time, not copied.
FROM python:3.11-slim@sha256:d53230baf257e695b3d3096b8bfe47bb24ebde171eb74b9d3c5164cf017849cf

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1

COPY certs/ /usr/local/share/ca-certificates/extra/
RUN update-ca-certificates
ENV SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt \
    REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt \
    PIP_CERT=/etc/ssl/certs/ca-certificates.crt

# Install exactly the pinned runtime + dev dependencies declared in pyproject.toml.
COPY pyproject.toml /tmp/pyproject.toml
RUN python - <<'EOF' > /tmp/requirements.txt
import tomllib
project = tomllib.load(open("/tmp/pyproject.toml", "rb"))["project"]
print("\n".join(project["dependencies"] + project["optional-dependencies"]["dev"]))
EOF
RUN pip install --no-cache-dir -r /tmp/requirements.txt

WORKDIR /work
ENTRYPOINT ["python", "-m", "pytest", "-p", "no:cacheprovider"]
