# STEP_33: the test runner plus DVC and PyArrow, for versioning dataset snapshots.
#
# The base already holds the project's pinned dependencies. They are passed as constraints, so
# adding DVC cannot move them. DVC usage analytics are disabled: nothing here may phone home.
#
# Build (any small empty directory works as the context; nothing is copied from it):
#   docker build -t project28-dataset-runner:py311 -f infrastructure/dataset-runner/Dockerfile <empty-dir>
FROM project28-test-runner:py311

ENV DVC_NO_ANALYTICS=1 DVC_SITE_CACHE_DIR=/tmp/dvc-site
RUN pip freeze > /tmp/constraints.txt \
    && pip install --no-cache-dir -c /tmp/constraints.txt dvc==3.67.1 pyarrow==26.0.1 \
    && pip check
ENTRYPOINT ["python"]
