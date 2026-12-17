"""Shared pytest configuration for the SmartAMR backend test suite.

The environment is configured *before* any backend module is imported so the
tests never load the developer's backend/.env (live database/LLM keys) and use
an isolated SQLite database instead.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

TEST_TMP_DIR = Path(tempfile.mkdtemp(prefix="smartamr_pytest_"))
TEST_DB_PATH = TEST_TMP_DIR / "smartamr_test.db"

os.environ["SMARTAMR_DISABLE_ENV_FILE"] = "true"
os.environ["SECRET_KEY"] = "test-secret-key-not-for-production-0123456789"
os.environ["ALGORITHM"] = "HS256"
os.environ["ACCESS_TOKEN_EXPIRE_MINUTES"] = "60"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["MODEL_PATH"] = str(BACKEND_DIR / "model.pkl")
os.environ["MODEL_URL"] = ""
os.environ["LLM_ENABLED"] = "false"
os.environ["RAG_ENABLED"] = "false"
os.environ["RAG_INDEX_DIR"] = str(TEST_TMP_DIR / "missing_index")
os.environ["FRONTEND_URL"] = "http://localhost:5173"

# Remove any ambient provider credentials so tests are deterministic/offline.
for _key in (
    "GROQ_API_KEY",
    "GOOGLE_API_KEY",
    "GOOGLE_AI_KEY",
    "OPENROUTER_API_KEY",
    "HUGGINGFACEHUB_API_TOKEN",
    "HF_TOKEN",
    "LLM_PROVIDER_ORDER",
    "GROQ_MODEL",
    "GOOGLE_MODEL",
    "OPENROUTER_MODEL",
):
    os.environ.pop(_key, None)


import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture
def client():
    """Fresh TestClient with a clean SQLite schema per test."""
    from db.database import Base, engine
    from main import app

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth_headers(client):
    """Sign up and log in a unique user, returning Authorization headers."""
    username = f"user_{uuid.uuid4().hex[:10]}"
    password = "secret12"
    signup = client.post(
        "/auth/signup", json={"username": username, "password": password}
    )
    assert signup.status_code == 200, signup.text
    login = client.post(
        "/auth/login", data={"username": username, "password": password}
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def prediction_payload():
    return {
        "diabetes": 0,
        "hypertension": 0,
        "hospital_before": 0,
        "infection_freq": 1,
        "age": 45,
        "gender": 1,
        "month": 6,
    }


@pytest.fixture
def prediction_context():
    return {
        "batch_id": "test-batch",
        "results": {
            "escherichia coli": {
                "prediction": "Resistant",
                "confidence": 0.8,
                "explanation": "Test explanation",
                "top_features": {"num__Age": 0.2},
                "suggestions": ["Meropenem (IPM)"],
                "antibiotic_predictions": {"IPM": "Susceptible"},
                "antibiotic_confidences": {"IPM": 0.9},
                "sources": ["Test source"],
            }
        },
    }


def pytest_sessionfinish(session, exitstatus):
    """Dispose the SQLite engine and remove the temporary test directory."""
    try:
        from db.database import engine

        engine.dispose()
    except Exception:
        pass
    shutil.rmtree(TEST_TMP_DIR, ignore_errors=True)
