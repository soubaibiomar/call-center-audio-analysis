# STEP_34: the dataset runner plus PyTorch (CUDA 12.6) and Transformers, for ASR fine-tuning.
#
# The base's pinned packages are constraints, so training cannot move them. Hugging Face is
# offline by default: checkpoints come from a local, checksum-verified folder only.
#
# Build (any small empty directory works as the context; nothing is copied from it):
#   docker build -t project28-training-runner:py311 -f infrastructure/training-runner/Dockerfile <empty-dir>
FROM project28-dataset-runner:py311

# pip 25.1+ resumes interrupted downloads; the PyTorch wheels are several GB.
RUN pip freeze > /tmp/constraints.txt \
    && pip install --no-cache-dir pip==25.3 \
    && pip install --no-cache-dir --timeout 120 --retries 10 --resume-retries 30 -c /tmp/constraints.txt \
        --extra-index-url https://download.pytorch.org/whl/cu126 torch==2.14.1+cu126 \
    && pip install --no-cache-dir --timeout 120 --retries 10 --resume-retries 30 -c /tmp/constraints.txt transformers==5.27.1 accelerate==1.16.0 \
    && pip check
# USE_HUB_KERNELS=NO: Transformers must not fetch precompiled third-party GPU code.
ENV USE_HUB_KERNELS=NO HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 TOKENIZERS_PARALLELISM=false \
    CUBLAS_WORKSPACE_CONFIG=:4096:8
ENTRYPOINT ["python"]
