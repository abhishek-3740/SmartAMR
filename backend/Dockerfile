# SmartAMR backend image.
# Verified against Python 3.12.7 (the version used for local tests/smoke runs).
FROM python:3.12.7-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/cache/huggingface \
    MODEL_PATH=/models/model.pkl

WORKDIR /app

# Install pinned dependencies first for better layer caching.
# Note: torch/sentence-transformers make this image large; one worker is used
# at runtime because the ML model and embedding model are loaded in-process.
COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# Copy application code. The real FAISS index is tracked in the repository.
# model.pkl is intentionally excluded by .dockerignore: it is downloaded from
# MODEL_URL into /models at startup or mounted/copied into the model volume.
COPY . .

# Writable locations for the model artifact and Hugging Face cache.
RUN groupadd --system app \
    && useradd --system --gid app --create-home app \
    && mkdir -p /models /cache/huggingface \
    && chown -R app:app /app /models /cache

USER app

EXPOSE 8000

# Liveness endpoint; /ready also checks DB/model/RAG/LLM configuration.
# start-period is generous because startup loads the 277 MB model artifact.
HEALTHCHECK --interval=30s --timeout=10s --start-period=180s --retries=3 \
    CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5).status == 200 else 1)"

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
