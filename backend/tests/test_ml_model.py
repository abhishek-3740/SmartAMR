"""ML tests against the real trained model artifact when present."""

import math
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
MODEL_PATH = BACKEND_DIR / "model.pkl"
HAS_MODEL = MODEL_PATH.is_file()

from core import model_loader  # noqa: E402
from core.explainability import get_top_features  # noqa: E402
from core.species import MODEL_SPECIES  # noqa: E402
from routes.predict import (  # noqa: E402
    ANTIBIOTIC_LABELS,
    _build_input_df,
    _summarize_model_output,
)
from schemas.prediction import PredictionRequest  # noqa: E402


def _request(species="escherichia coli"):
    return PredictionRequest(
        diabetes=0,
        hypertension=1,
        hospital_before=0,
        infection_freq=1,
        age=45,
        gender=1,
        month=6,
        souches=species,
    )


class TestModelLoaderValidation:
    def test_rejects_artifact_without_required_methods(self):
        with pytest.raises(RuntimeError, match="predict\\(\\) and predict_proba\\(\\)"):
            model_loader._validate_loaded_model(object())

    def test_missing_file_without_model_url_raises_clear_error(self, tmp_path, monkeypatch):
        with monkeypatch.context() as patched:
            patched.setattr(model_loader, "MODEL_PATH", str(tmp_path / "missing.pkl"))
            patched.setattr(model_loader, "MODEL_URL", "")
            model_loader.reset_model_cache()
            with pytest.raises(RuntimeError, match="MODEL_URL is not configured"):
                model_loader.load_model()
        # Restore the cached real model for later tests now that the patched
        # path has been undone.
        model_loader.reset_model_cache()
        if HAS_MODEL:
            model_loader.load_model()


@pytest.mark.skipif(not HAS_MODEL, reason="real model.pkl artifact is not available")
class TestRealModel:
    def test_load_model_validates_real_artifact(self):
        model = model_loader.load_model()
        assert model is not None
        assert model_loader.is_model_loaded()
        assert hasattr(model, "predict")
        assert hasattr(model, "predict_proba")

    def test_all_supported_species_produce_valid_15_antibiotic_outputs(self):
        model = model_loader.load_model()
        for species in MODEL_SPECIES:
            input_df = _build_input_df(_request(species.upper()))
            assert input_df.iloc[0]["Souches"] == species
            (
                overall,
                confidence,
                rag_prediction,
                antibiotic_predictions,
                antibiotic_confidences,
            ) = _summarize_model_output(model, input_df)

            assert overall in {"Resistant", "Susceptible"}
            assert 0.0 <= confidence <= 1.0
            assert list(antibiotic_predictions.keys()) == ANTIBIOTIC_LABELS
            assert list(antibiotic_confidences.keys()) == ANTIBIOTIC_LABELS
            assert set(antibiotic_predictions.values()) <= {"Resistant", "Susceptible"}
            assert all(0.0 <= c <= 1.0 for c in antibiotic_confidences.values())
            assert species in rag_prediction or "Overall:" in rag_prediction

    def test_species_encoding_is_not_silently_zeroed(self):
        # Verify the canonical species actually reaches the fitted encoder
        # categories (an unknown/capitalized value would be zero-encoded).
        model = model_loader.load_model()
        input_df = _build_input_df(_request("Escherichia coli"))
        assert input_df.iloc[0]["Souches"] == "escherichia coli"
        encoder = None
        if hasattr(model, "named_steps"):
            for step in model.named_steps.values():
                if hasattr(step, "categories_"):
                    encoder = step
                    break
        if encoder is not None:
            assert "escherichia coli" in list(encoder.categories_[0])

    def test_shap_returns_real_feature_contributions(self):
        input_df = _build_input_df(_request("klebsiella pneumoniae"))
        features = get_top_features(input_df, top_n=3)
        assert isinstance(features, dict)
        assert 1 <= len(features) <= 3
        assert all(isinstance(v, float) for v in features.values())
        assert all(math.isfinite(v) for v in features.values())
