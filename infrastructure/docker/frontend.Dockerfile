# syntax=docker/dockerfile:1
# Dedicated hardened frontend container for call-center-analysis:
# Builds apps/web (dist-workspace + dist) via the same WEB_BUILD_MODE=ci|prebuilt stages
# as app.Dockerfile and serves them from unprivileged Nginx (UID 101, read-only rootfs),
# reverse-proxying /api/, /health, /ready, /openapi.json, and live WebSockets to api:8000.

ARG NODE_IMAGE=node:24-bookworm-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202
ARG NGINX_IMAGE=nginxinc/nginx-unprivileged:stable-alpine@sha256:f5116ed4606f3eb015dd4a8e28cb9b351476dc0ad4bc6e9f93b19cec130cdf03
ARG WEB_BUILD_MODE=ci

FROM ${NODE_IMAGE} AS web-ci
WORKDIR /repo/apps/web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN --mount=type=bind,from=certs,target=/extra-ca \
    cat /extra-ca/*.crt > /tmp/extra-ca.pem 2>/dev/null || true; \
    if [ -s /tmp/extra-ca.pem ]; then export NODE_EXTRA_CA_CERTS=/tmp/extra-ca.pem; fi; \
    npm ci --no-audit --no-fund && rm -f /tmp/extra-ca.pem
COPY apps/web/ ./
COPY docs/data/cards/ /repo/docs/data/cards/
RUN npm run build

FROM scratch AS web-prebuilt
COPY apps/web/dist/ /repo/apps/web/dist/
COPY apps/web/dist-workspace/ /repo/apps/web/dist-workspace/

FROM web-${WEB_BUILD_MODE} AS web

FROM ${NGINX_IMAGE} AS runtime
COPY infrastructure/docker/nginx-frontend.conf /etc/nginx/nginx.conf
COPY --from=web /repo/apps/web/dist/ /usr/share/nginx/html/review-ui/
COPY --from=web /repo/apps/web/dist-workspace/ /usr/share/nginx/html/workspace/
USER 101:101
EXPOSE 8080
ENTRYPOINT ["nginx", "-g", "daemon off;"]
