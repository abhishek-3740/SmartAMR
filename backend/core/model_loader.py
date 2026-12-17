# core/model_loader.py
"""Lazy, validated loading of the trained SmartAMR ML pipeline."""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

import joblib

from core.config import BASE_DIR as _CONFIG_BASE_DIR
from core.config import settings

logger = logging.getLogger(__name__)

BASE_DIR = str(_CONFIG_BASE_DIR)
MODEL_PATH = settings.MODEL_PATH or os.path.join(BASE_DIR, "model.pkl")
MODEL_URL = settings.MODEL_URL

model = None
_load_lock = threading.Lock()


def _expected_antibiotic_outputs() -> int:
    return 15


def _validate_loaded_model(candidate) -> None:
    """Validate that the artifact is a usable prediction pipeline."""
    if not hasattr(candidate, "predict") or not hasattr(candidate, "predict_proba"):
        raise RuntimeError(
            "Loaded model artifact is invalid: expected an estimator with "
            "predict() and predict_proba() methods."
        )

    # Dry-run prediction to verify the pipeline can process a valid row and
    # still produces the 15 antibiotic outputs.
    try:
        import pandas as pd

        sample = pd.DataFrame(
            [
                {
                    "Diabetes": 0.0,
                    "Hypertension": 0.0,
                    "Hospital_before": 0.0,
                    "Infection_Freq": 0.0,
                    "Age": 45.0,
                    "Gender": 1.0,
                    "Month": 1.0,
                    "Souches": "escherichia coli",
                }
            ],
            columns=[
                "Diabetes",
                "Hypertension",
                "Hospital_before",
                "Infection_Freq",
                "Age",
                "Gender",
                "Month",
                "Souches",
            ],
        )
        prediction = candidate.predict(sample)[0]
        values = prediction.tolist() if hasattr(prediction, "tolist") else list(prediction)
        if len(values) != _expected_antibiotic_outputs():
            raise RuntimeError(
                f"Loaded model produces {len(values)} outputs; expected "
                f"{_expected_antibiotic_outputs()}."
            )
        probabilities = candidate.predict_proba(sample)
        if not isinstance(probabilities, (list, tuple)) or len(probabilities) != len(values):
            raise RuntimeError(
                "Loaded model predict_proba() output structure is invalid."
            )
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"Loaded model failed validation dry-run: {exc}") from exc


def _download_model(destination: str) -> None:
    if not MODEL_URL:
        raise RuntimeError(
            f"Model file not found at '{destination}' and MODEL_URL is not configured."
        )

    destination_path = Path(destination)
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = destination_path.with_suffix(destination_path.suffix + ".part")

    if temp_path.exists():
        temp_path.unlink()

    logger.info("[MODEL] Model not found locally; downloading to %s", destination_path)
    try:
        if "drive.google.com" in MODEL_URL:
            import gdown

            result = gdown.download(MODEL_URL, str(temp_path), quiet=False, fuzzy=True)
            if not result or not Path(result).exists():
                raise RuntimeError(
                    "Google Drive download returned no file (the file may be "
                    "rate-limited/quota-exceeded or inaccessible)."
                )
        else:
            import urllib.request

            with urllib.request.urlopen(MODEL_URL, timeout=120) as response:
                if getattr(response, "status", 200) != 200:
                    raise RuntimeError(f"Download failed with HTTP {response.status}")
                with open(temp_path, "wb") as handle:
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        handle.write(chunk)

        if not temp_path.exists() or temp_path.stat().st_size == 0:
            raise RuntimeError("Downloaded model file is missing or empty.")
        os.replace(temp_path, destination_path)
        logger.info(
            "[MODEL] Download complete (%s bytes)",
            destination_path.stat().st_size,
        )
    except Exception as exc:
        if temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass
        if isinstance(exc, RuntimeError):
            raise
        raise RuntimeError(
            f"Failed to download model from MODEL_URL: {exc}"
        ) from exc


def load_model():
    """Load and validate the model once; cache it in memory."""
    global model

    if model is not None:
        return model

    with _load_lock:
        if model is not None:
            return model

        if not os.path.exists(MODEL_PATH):
            _download_model(MODEL_PATH)

        logger.info("[MODEL] Loading model from %s", MODEL_PATH)
        try:
            candidate = joblib.load(MODEL_PATH)
        except Exception as exc:
            raise RuntimeError(
                f"Failed to load model artifact from '{MODEL_PATH}': {exc}"
            ) from exc

        _validate_loaded_model(candidate)
        model = candidate
        logger.info("[MODEL] Model loaded and validated successfully")
        return model


def is_model_loaded() -> bool:
    return model is not None


def reset_model_cache() -> None:
    """Clear the cached model (used by tests)."""
    global model
    model = None
