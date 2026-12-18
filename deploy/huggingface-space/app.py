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

import gradio as gr  # noqa: E402
import uvicorn  # noqa: E402

try:
    import spaces

    @spaces.GPU
    def _gpu_ready() -> str:
        """Tiny ZeroGPU probe so ZeroGPU hardware accepts app startup."""
        return "ok"

except ImportError:  # CPU-only Gradio/Static runtimes do not ship `spaces`.
    spaces = None

    def _gpu_ready() -> str:
        return "ok"

from main import app as fastapi_app  # noqa: E402


def _log_port_owners(port: int) -> None:
    """Best-effort startup diagnostic for ports held by another process."""
    inodes = set()
    for path in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(path, encoding="utf-8") as fh:
                lines = fh.read().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            parts = line.split()
            if len(parts) < 10 or parts[3] != "0A":
                continue
            try:
                local_port = int(parts[1].rsplit(":", 1)[1], 16)
            except ValueError:
                continue
            if local_port == port:
                inodes.add(parts[9])
    owners = []
    if inodes:
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            fd_dir = f"/proc/{pid}/fd"
            try:
                fds = os.listdir(fd_dir)
            except OSError:
                continue
            for fd in fds:
                try:
                    link = os.readlink(f"{fd_dir}/{fd}")
                except OSError:
                    continue
                if link.startswith("socket:[") and link[8:-1] in inodes:
                    try:
                        with open(f"/proc/{pid}/cmdline", "rb") as cmd_fh:
                            cmd = cmd_fh.read().replace(b"\x00", b" ").decode("utf-8", "replace")
                    except OSError:
                        cmd = "?"
                    owners.append((pid, cmd[:250]))
                    break
    print(
        f"[PORT-DIAG] port={port} inodes={sorted(inodes)} "
        f"owners={sorted(set(owners))} PORT={os.getenv('PORT')!r} "
        f"GRADIO_SERVER_PORT={os.getenv('GRADIO_SERVER_PORT')!r}",
        flush=True,
    )


with gr.Blocks(title="SmartAMR Backend") as demo:
    gr.Markdown(
        "# SmartAMR Backend\n\n"
        "The FastAPI backend is running.\n\n"
        "- API docs: `/docs`\n"
        "- Readiness: `/ready`\n"
        "- Liveness: `/health`"
    )
    probe_out = gr.Textbox(label="ZeroGPU probe")
    gr.Button("GPU probe").click(fn=_gpu_ready, outputs=probe_out)

app = gr.mount_gradio_app(fastapi_app, demo, path="/gradio", ssr_mode=False)


if __name__ == "__main__":
    target_port = int(os.getenv("GRADIO_SERVER_PORT") or 7860)
    _log_port_owners(target_port)
    uvicorn.run(app, host="0.0.0.0", port=target_port)
