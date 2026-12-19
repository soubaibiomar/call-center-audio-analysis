# syntax=docker/dockerfile:1
# GPU worker (STEP_41): the application image plus the CUDA 12 user-space libraries.
# Built only for the "live" profile. The NVIDIA driver comes from the host through the
# NVIDIA container runtime; no model is downloaded or copied.
ARG APP_IMAGE=project28-app:0.41.0
FROM ${APP_IMAGE}
USER root
COPY requirements.gpu.txt /tmp/requirements.gpu.txt
RUN --mount=type=bind,from=certs,target=/extra-ca \
    cat /etc/ssl/certs/ca-certificates.crt > /tmp/ca.pem && (cat /extra-ca/*.crt >> /tmp/ca.pem 2>/dev/null || true) \
 && PIP_CERT=/tmp/ca.pem pip install -r /tmp/requirements.gpu.txt && rm /tmp/ca.pem \
 && find /usr/local/lib -type d -path '*/site-packages/nvidia/*/lib' > /etc/ld.so.conf.d/project28-nvidia.conf \
 && test -s /etc/ld.so.conf.d/project28-nvidia.conf && ldconfig && rm /tmp/requirements.gpu.txt
USER appuser
CMD ["python", "-m", "services.gpu_lease", "live", "--", "python", "-m", "services.workers.runtime", "gpu"]
