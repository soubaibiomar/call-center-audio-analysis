# MLflow tracking server with authentication. The official image lacks Flask-WTF, which the
# basic-auth application needs. The build context holds the two wheels, downloaded with the
# project's test runner, so this image needs no network and no extra certificate:
#   docker run --rm -v <context>:/w --entrypoint pip project28-test-runner:py311 \
#     download --no-deps -d /w Flask-WTF==1.2.2 WTForms==3.2.1
FROM ghcr.io/mlflow/mlflow:v3.17.2@sha256:2cc40b3208991940d824d04f339833a0b69507569012aa5ec545690608602fc0
COPY *.whl /tmp/wheels/
RUN printf '%s\n' \
      'Flask-WTF==1.2.2 --hash=sha256:e93160c5c5b6b571cf99300b6e01b72f9a101027cab1579901f8b10c5daf0b70' \
      'WTForms==3.2.1 --hash=sha256:583bad77ba1dd7286463f21e11aa3043ca4869d03575921d1a1698d0715e0fd4' \
      > /tmp/requirements.txt \
    && pip install --no-cache-dir --no-index --find-links /tmp/wheels --require-hashes --no-deps \
      -r /tmp/requirements.txt \
    && python -c "import flask_wtf" && rm -rf /tmp/wheels \
    && useradd --uid 10001 --create-home mlflow \
    && mkdir -p /data && chown 10001:10001 /data
ENV MLFLOW_DISABLE_TELEMETRY=true DO_NOT_TRACK=true PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
