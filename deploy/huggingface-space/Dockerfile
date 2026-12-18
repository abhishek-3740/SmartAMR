# Hugging Face Space (Docker SDK) image for the SmartAMR backend.
# Free CPU Basic Spaces provide 2 vCPU + 16 GB RAM and an ephemeral disk, so
# the ML model and embedding model are baked into the image at build time.
FROM python:3.12.7-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/home/user/.cache/huggingface \
    MODEL_PATH=/home/user/app/model.pkl \
    MODEL_URL="" \
    PORT=7860

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
# Install the CPU-only PyTorch wheel first so Linux does not pull multi-GB
# NVIDIA CUDA wheels onto a CPU Space. requirements.txt then sees torch
# 2.11.0 already satisfied.
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir torch==2.11.0+cpu --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH

WORKDIR /home/user/app
COPY --chown=user:user . .

# Preload the public SmartAMR model artifact and embedding model into the image
# so cold starts do not depend on Google Drive / Hugging Face downloads.
RUN python -c "from huggingface_hub import hf_hub_download; import shutil; p = hf_hub_download(repo_id='abhishek-3740/SmartAMR', filename='model.pkl'); shutil.copyfile(p, '/home/user/app/model.pkl')" \
    && python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"

EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=10s --start-period=180s --retries=3 \
    CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:7860/health', timeout=5).status == 200 else 1)"

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "7860", "--workers", "1"]
