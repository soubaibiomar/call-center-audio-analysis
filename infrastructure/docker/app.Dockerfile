# syntax=docker/dockerfile:1
# Project 28 application image (STEP_41): API + workers + the built web workspace.
#
# One image runs the API (uvicorn), the CPU worker and the database migration job; Compose
# picks the command. The web workspace is built in the first stage and served by the API at
# /workspace and /review-ui, so every route uses the same origin and the same configuration,
# and no stylesheet or font is fetched from a CDN. No model, dataset, key or password is
# copied into the image: models are mounted read-only and secrets arrive as Compose secrets.

ARG NODE_IMAGE=node:24-bookworm-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202
ARG PYTHON_IMAGE=python:3.11-slim@sha256:d53230baf257e695b3d3096b8bfe47bb24ebde171eb74b9d3c5164cf017849cf
ARG WEB_BUILD_MODE=ci

FROM ${NODE_IMAGE} AS web-ci
WORKDIR /repo/apps/web
COPY apps/web/package.json apps/web/package-lock.json ./
# Optional extra roots (context "certs", see infrastructure/docker/certs/README.md), used only
# for this download and not kept in the image.
RUN --mount=type=bind,from=certs,target=/extra-ca \
    cat /extra-ca/*.crt > /tmp/extra-ca.pem 2>/dev/null || true; \
    if [ -s /tmp/extra-ca.pem ]; then export NODE_EXTRA_CA_CERTS=/tmp/extra-ca.pem; fi; \
    npm ci --no-audit --no-fund && rm -f /tmp/extra-ca.pem
COPY apps/web/ ./
# Two test files import the published dataset cards; the type check needs them.
COPY docs/data/cards/ /repo/docs/data/cards/
RUN npm run build

FROM scratch AS web-prebuilt
COPY apps/web/dist/ /repo/apps/web/dist/
COPY apps/web/dist-workspace/ /repo/apps/web/dist-workspace/

FROM web-${WEB_BUILD_MODE} AS web

FROM ${PYTHON_IMAGE} AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 LANGCHAIN_TRACING_V2=false \
    GRADIO_ANALYTICS_ENABLED=false
WORKDIR /app
# Exactly the pinned runtime dependencies from pyproject.toml (no dev tools in the image).
COPY pyproject.toml ./
RUN --mount=type=bind,from=certs,target=/extra-ca \
    python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml','rb'))['project']['dependencies']))" > /tmp/requirements.txt \
 && cat /etc/ssl/certs/ca-certificates.crt > /tmp/ca.pem \
 && (cat /extra-ca/*.crt >> /tmp/ca.pem 2>/dev/null || true) \
 && PIP_CERT=/tmp/ca.pem pip install -r /tmp/requirements.txt \
 && rm /tmp/requirements.txt /tmp/ca.pem
COPY alembic.ini ./
COPY migrations/ ./migrations/
COPY configs/ ./configs/
COPY infrastructure/monitoring/ ./infrastructure/monitoring/
COPY ml/ ./ml/
COPY src/ ./src/
COPY services/ ./services/
COPY scripts/local_identity.py ./scripts/local_identity.py
COPY --from=web /repo/apps/web/dist/ ./apps/web/dist/
COPY --from=web /repo/apps/web/dist-workspace/ ./apps/web/dist-workspace/
RUN useradd --create-home --uid 1000 appuser
USER appuser
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "services.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
