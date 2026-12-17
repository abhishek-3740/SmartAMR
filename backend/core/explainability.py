# core/explainability.py
import logging

import numpy as np
import pandas as pd
import shap

from core.model_loader import load_model

logger = logging.getLogger(__name__)


def get_top_features(input_df: pd.DataFrame, top_n: int = 3) -> dict:
    """
    Computes SHAP values for a single prediction row.
    Handles both raw sklearn estimators and Pipeline objects.
    Returns a dict of {feature_name: shap_value} sorted by importance.

    If SHAP computation fails, the error is logged and an empty dict is
    returned rather than fabricated feature importances.
    """
    model = load_model()

    try:
        if hasattr(model, "named_steps"):
            estimator = list(model.named_steps.values())[-1]
            X = model[:-1].transform(input_df)
            feature_names = (
                model[:-1].get_feature_names_out()
                if hasattr(model[:-1], "get_feature_names_out")
                else input_df.columns.tolist()
            )
        else:
            estimator = model
            X = input_df.values
            feature_names = input_df.columns.tolist()

        explainer = shap.TreeExplainer(estimator)
        shap_vals = np.asarray(explainer.shap_values(X))

        if shap_vals.ndim == 3:
            if shap_vals.shape[0] == len(X):
                vals = np.abs(shap_vals[0]).mean(axis=-1)
            else:
                vals = np.abs(shap_vals[:, 0, :]).mean(axis=0)
        elif shap_vals.ndim == 2:
            vals = np.abs(shap_vals[0])
        else:
            vals = np.abs(shap_vals).reshape(-1)

        ranked = sorted(
            zip(feature_names, vals.tolist()),
            key=lambda x: abs(x[1]),
            reverse=True,
        )
        return {k: round(float(v), 4) for k, v in ranked[:top_n]}

    except Exception:
        logger.exception("[SHAP] Failed to compute feature explanations")
        return {}
