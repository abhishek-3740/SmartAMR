"""Entrypoint for the free Hugging Face Gradio SDK Space.

The Gradio runtime starts this file and expects a server on port 7860. We mount
a minimal Gradio page under /gradio while serving the full FastAPI backend
(auth, predict, chat, health, ready, docs) at the root paths.
"""

import os

from huggingface_hub import hf_hub_download

# Make the public model artifact available before importing the FastAPI app
# (core.config reads MODEL_PATH at import time). preload_from_hub in the Space
# README caches this file during build; hf_hub_download reuses the cache.
MODEL_REPO = "abhishek-3740/SmartAMR"
_model_path = hf_hub_download(repo_id=MODEL_REPO, filename="model.pkl")
os.environ.setdefault("MODEL_PATH", _model_path)
os.environ.setdefault("MODEL_URL", "")

try:
    import spaces

    @spaces.GPU
    def _gpu_ready() -> str:
        """Tiny ZeroGPU marker so ZeroGPU hardware accepts app startup."""
        return "ok"

except ImportError:  # CPU-only Gradio/Static runtimes do not ship `spaces`.
    spaces = None

import gradio as gr  # noqa: E402
import uvicorn  # noqa: E402

from main import app as fastapi_app  # noqa: E402

with gr.Blocks(title="SmartAMR Backend") as demo:
    gr.Markdown(
        "# SmartAMR Backend\n\n"
        "The FastAPI backend is running.\n\n"
        "- API docs: `/docs`\n"
        "- Readiness: `/ready`\n"
        "- Liveness: `/health`"
    )

app = gr.mount_gradio_app(fastapi_app, demo, path="/gradio")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=7860, workers=1)
