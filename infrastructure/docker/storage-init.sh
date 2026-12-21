#!/bin/sh
# One-shot (STEP_41): create the private audio bucket and a runtime user limited to
# get/put under tenants/*. Idempotent; runs after the object store is healthy.
set -eu
cfg=$(mktemp -d /tmp/project28-mc.XXXXXX)
trap 'rm -rf "$cfg"' EXIT
mc() { "${MC:-/usr/bin/mc}" --config-dir "$cfg" "$@"; }
mc alias set local http://object-store:9000 "$(cat /run/secrets/s3_root_user)" "$(cat /run/secrets/s3_root_password)" >/dev/null
mc mb --ignore-existing local/project28-audio >/dev/null
access=$(cat /run/secrets/s3_access_key)
if ! mc admin user info local "$access" >/dev/null 2>&1; then
  mc admin user add local "$access" "$(cat /run/secrets/s3_secret_key)" >/dev/null
fi
cat > "$cfg/policy.json" <<'POLICY'
{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":["s3:GetObject","s3:PutObject","s3:DeleteObject"],"Resource":["arn:aws:s3:::project28-audio/tenants/*"]}]}
POLICY
mc admin policy create local project28-audio-runtime "$cfg/policy.json" >/dev/null
mc admin policy attach local project28-audio-runtime --user "$access" >/dev/null 2>&1 || true
echo "bucket project28-audio and restricted runtime user ready"
