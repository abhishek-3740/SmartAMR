# routes/predict.py
import logging
import uuid
from typing import List

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from core.config import settings
from core.explainability import get_top_features
from core.model_loader import load_model
from core.security import get_current_user
from core.species import normalize_species, UnsupportedSpeciesError
from db.database import get_db
from models.prediction import Prediction
from models.user import User
from schemas.prediction import (
    BatchPredictionRequest,
    BatchPredictionResponse,
    LatestPredictionResponse,
    PredictionRequest,
    PredictionResponse,
    SavedPredictionItem,
)
from services.sql_stats import get_historical_stats

router = APIRouter(prefix="/predict", tags=["Predict"])
logger = logging.getLogger(__name__)

# ── Exact antibiotic output order expected by the trained model ──────────────
ANTIBIOTIC_LABELS = [
    "AMX/AMP",
    "AMC",
    "CZ",
    "FOX",
    "CTX/CRO",
    "IPM",
    "GEN",
    "AN",
    "Acide nalidixique",
    "ofx",
    "CIP",
    "C",
    "Co-trimoxazole",
    "Furanes",
    "colistine",
]

_SPECIES_COLUMNS = [
    "Diabetes",
    "Hypertension",
    "Hospital_before",
    "Age",
    "Gender",
    "Month",
    "Infection_Freq",
    "Souches",
]


def _build_input_df(request: PredictionRequest) -> pd.DataFrame:
    """
    Constructs the feature vector for the model.
    The scikit-learn pipeline handles the one-hot encoding internally,
    so we pass the canonical raw 'Souches' value and 'Month' column.
    """
    canonical_species = normalize_species(request.souches)
    row = {
        "Diabetes":        float(request.diabetes),
        "Hypertension":    float(request.hypertension),
        "Hospital_before": float(request.hospital_before),
        "Infection_Freq":  float(request.infection_freq),
        "Age":             float(request.age),
        "Gender":          float(request.gender),
        "Month":           float(request.month),
        "Souches":         canonical_species,
    }

    return pd.DataFrame([row], columns=_SPECIES_COLUMNS)


def _summarize_model_output(model, input_df: pd.DataFrame):
    """
    Converts raw multi-label model output into human-readable dicts.
    Returns overall prediction, confidence, RAG string, per-antibiotic maps.
    """
    raw_prediction = model.predict(input_df)[0]

    prediction_values = (
        raw_prediction.tolist()
        if hasattr(raw_prediction, "tolist")
        else list(raw_prediction)
    )
    prediction_values = [int(v) for v in prediction_values]

    if len(prediction_values) != len(ANTIBIOTIC_LABELS):
        raise RuntimeError(
            f"Model returned {len(prediction_values)} antibiotic outputs; "
            f"expected {len(ANTIBIOTIC_LABELS)}."
        )
    labels = ANTIBIOTIC_LABELS

    antibiotic_predictions = {
        ab: ("Resistant" if val == 1 else "Susceptible")
        for ab, val in zip(labels, prediction_values)
    }

    antibiotic_confidences = {}
    probability_sets = model.predict_proba(input_df)

    if not isinstance(probability_sets, (list, tuple)) or len(probability_sets) != len(labels):
        raise RuntimeError(
            "Model predict_proba returned an unexpected structure; "
            "could not compute per-antibiotic confidences."
        )

    for idx, ab in enumerate(labels):
        class_probs = probability_sets[idx][0]
        # class_probs[1] = P(Resistant), class_probs[0] = P(Susceptible)
        if len(class_probs) > 1:
            resistant_prob = float(class_probs[1])
        else:
            resistant_prob = float(class_probs[0])

        predicted_label = antibiotic_predictions[ab]
        confidence = (
            resistant_prob
            if predicted_label == "Resistant"
            else 1.0 - resistant_prob
        )
        antibiotic_confidences[ab] = round(confidence, 4)

    resistant_list   = [ab for ab, lbl in antibiotic_predictions.items() if lbl == "Resistant"]
    susceptible_list = [ab for ab, lbl in antibiotic_predictions.items() if lbl == "Susceptible"]

    overall_prediction = (
        "Resistant"
        if len(resistant_list) >= len(susceptible_list)
        else "Susceptible"
    )
    overall_confidence = (
        round(sum(antibiotic_confidences.values()) / len(antibiotic_confidences), 4)
        if antibiotic_confidences
        else 0.0
    )

    rag_prediction = (
        f"Overall: {overall_prediction}. "
        f"Resistant to: {', '.join(resistant_list) if resistant_list else 'none'}. "
        f"Susceptible to: {', '.join(susceptible_list) if susceptible_list else 'none'}."
    )

    return (
        overall_prediction,
        overall_confidence,
        rag_prediction,
        antibiotic_predictions,
        antibiotic_confidences,
    )


def _build_input_dict(request: PredictionRequest) -> dict:
    """Human-readable input record stored in the database."""
    return {
        "Diabetes":        request.diabetes,
        "Hypertension":    request.hypertension,
        "Hospital_before": request.hospital_before,
        "Age":             request.age,
        "Gender":          request.gender,
        "month":           request.month,
        "Infection_Freq":  request.infection_freq,
        "Souches":         request.souches,
    }


def _get_model_or_503():
    try:
        return load_model()
    except Exception as exc:
        logger.exception("[PREDICT] ML model is unavailable")
        raise HTTPException(
            status_code=503,
            detail=f"Prediction model unavailable: {exc}",
        )


def _predict_one(request: PredictionRequest, model, db: Session) -> tuple[
    Prediction,
    PredictionResponse,
]:
    """Run ML prediction, SHAP, stats, RAG and build the persistence row."""
    input_df = _build_input_df(request)
    input_dict = _build_input_dict(request)

    (
        prediction,
        confidence,
        rag_prediction,
        antibiotic_predictions,
        antibiotic_confidences,
    ) = _summarize_model_output(model, input_df)

    top_features = get_top_features(input_df)
    local_stats = get_historical_stats(souches=request.souches, db=db)

    sources: list[str] = []
    if not settings.RAG_ENABLED:
        explanation = (
            "Guideline-grounded clinical explanation is disabled "
            "(RAG_ENABLED=false). Please consult a physician and validated local "
            "guidelines."
        )
        suggestions = []
    else:
        try:
            from services.langchain_rag import generate_suggestions

            rag_out = generate_suggestions(
                species=request.souches,
                prediction=rag_prediction,
                top_features=top_features,
                local_stats=local_stats,
            )
            explanation = rag_out.explanation
            suggestions = rag_out.suggestions
            sources = list(getattr(rag_out, "sources", []) or [])
        except Exception:
            logger.exception("[RAG] Suggestion generation failed for %s", request.souches)
            explanation = (
                "Guideline-grounded clinical explanation is currently unavailable. "
                "Please consult a physician and validated local guidelines."
            )
            suggestions = []
            sources = []

    entry = Prediction(
        input_data=input_dict,
        prediction=prediction,
        confidence=confidence,
        top_features=top_features,
        llm_explanation=explanation,
        suggested_antibiotics=suggestions,
        antibiotic_predictions=antibiotic_predictions,
        antibiotic_confidences=antibiotic_confidences,
        sources=sources,
    )

    response = PredictionResponse(
        prediction=prediction,
        confidence=confidence,
        explanation=explanation,
        top_features=top_features,
        suggestions=suggestions,
        antibiotic_predictions=antibiotic_predictions,
        antibiotic_confidences=antibiotic_confidences,
        sources=sources,
    )
    return entry, response


@router.post("/", response_model=PredictionResponse)
def predict(
    request: PredictionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    model = _get_model_or_503()
    entry, response = _predict_one(request, model, db)
    entry.user_id = current_user.id

    try:
        db.add(entry)
        db.commit()
        db.refresh(entry)
    except OperationalError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception("[PREDICT] Failed to persist prediction")
        raise HTTPException(status_code=503, detail="Could not save prediction.")

    return response


# ── Batch Prediction ──────────────────────────────────────────────────────────

@router.post("/batch", response_model=BatchPredictionResponse, tags=["Predict"])
def predict_batch(
    request: BatchPredictionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Run predictions for multiple bacteria for the same patient profile.
    """
    model = _get_model_or_503()
    batch_id = uuid.uuid4().hex
    all_results = {}
    entries: list[Prediction] = []

    for souche in request.souches_list:
        single_request = PredictionRequest(
            diabetes=request.diabetes,
            hypertension=request.hypertension,
            hospital_before=request.hospital_before,
            infection_freq=request.infection_freq,
            age=request.age,
            gender=request.gender,
            month=request.month,
            souches=souche,
        )
        entry, response = _predict_one(single_request, model, db)
        entry.user_id = current_user.id
        entry.batch_id = batch_id
        entries.append(entry)
        all_results[souche] = response

    try:
        db.add_all(entries)
        db.commit()
    except OperationalError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception("[PREDICT] Failed to persist batch predictions")
        raise HTTPException(status_code=503, detail="Could not save predictions.")

    return BatchPredictionResponse(results=all_results, batch_id=batch_id)


# ── Prediction history ────────────────────────────────────────────────────────

def _entry_to_response(entry: Prediction) -> PredictionResponse:
    return PredictionResponse(
        prediction=entry.prediction or "Unknown",
        confidence=float(entry.confidence or 0.0),
        explanation=entry.llm_explanation or "",
        top_features=entry.top_features or {},
        suggestions=entry.suggested_antibiotics or [],
        antibiotic_predictions=entry.antibiotic_predictions or {},
        antibiotic_confidences=entry.antibiotic_confidences or {},
        sources=entry.sources or [],
    )


def _entry_to_item(entry: Prediction) -> SavedPredictionItem:
    return SavedPredictionItem(
        id=entry.id,
        batch_id=entry.batch_id,
        created_at=entry.created_at,
        input_data=entry.input_data or {},
        prediction=entry.prediction or "Unknown",
        confidence=float(entry.confidence or 0.0),
        explanation=entry.llm_explanation or "",
        top_features=entry.top_features or {},
        suggestions=entry.suggested_antibiotics or [],
        antibiotic_predictions=entry.antibiotic_predictions or {},
        antibiotic_confidences=entry.antibiotic_confidences or {},
        sources=entry.sources or [],
    )


def _profile_from_input(input_data: dict) -> dict | None:
    if not input_data:
        return None
    try:
        return {
            "diabetes": int(input_data["Diabetes"]),
            "hypertension": int(input_data["Hypertension"]),
            "hospital_before": int(input_data["Hospital_before"]),
            "age": int(input_data["Age"]),
            "gender": int(input_data["Gender"]),
            "month": int(input_data.get("month", input_data.get("Month"))),
            "infection_freq": int(input_data["Infection_Freq"]),
        }
    except (KeyError, TypeError, ValueError):
        return None


@router.get("/history", response_model=List[SavedPredictionItem])
def get_prediction_history(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = (
        db.query(Prediction)
        .filter(Prediction.user_id == current_user.id)
        .order_by(Prediction.created_at.desc(), Prediction.id.desc())
        .limit(limit)
        .all()
    )
    return [_entry_to_item(row) for row in rows]


@router.get("/history/latest", response_model=LatestPredictionResponse)
def get_latest_prediction(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    latest = (
        db.query(Prediction)
        .filter(Prediction.user_id == current_user.id)
        .order_by(Prediction.created_at.desc(), Prediction.id.desc())
        .first()
    )
    if latest is None:
        raise HTTPException(status_code=404, detail="No predictions found.")

    if latest.batch_id:
        rows = (
            db.query(Prediction)
            .filter(
                Prediction.user_id == current_user.id,
                Prediction.batch_id == latest.batch_id,
            )
            .order_by(Prediction.created_at.asc(), Prediction.id.asc())
            .all()
        )
    else:
        rows = [latest]

    results: dict[str, PredictionResponse] = {}
    profile = None
    for row in rows:
        input_data = row.input_data or {}
        raw_species = input_data.get("Souches")
        if not raw_species:
            continue
        try:
            canonical = normalize_species(raw_species)
        except UnsupportedSpeciesError:
            logger.warning("[PREDICT] Legacy unsupported species %r in history", raw_species)
            canonical = str(raw_species)
        if profile is None:
            profile = _profile_from_input(input_data)
        results[canonical] = _entry_to_response(row)

    if not results:
        raise HTTPException(status_code=404, detail="No usable prediction history found.")

    return LatestPredictionResponse(
        batch_id=latest.batch_id,
        profile=profile,
        created_at=latest.created_at,
        results=results,
    )
