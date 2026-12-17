"""Health/readiness endpoints and SQL historical statistics tests."""

import json
from types import SimpleNamespace

import pytest

import main as main_module
from core.config import settings
from db.database import SessionLocal, get_db
from models.prediction import Prediction
from services.rag_index import write_index_metadata
from services.sql_stats import get_historical_stats


@pytest.fixture(autouse=True)
def clean_provider_env(monkeypatch):
    for name in (
        "GROQ_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_AI_KEY",
        "OPENROUTER_API_KEY",
        "LLM_PROVIDER_ORDER",
    ):
        monkeypatch.delenv(name, raising=False)


class TestHealthEndpoints:
    def test_health_is_liveness_only(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert client.get("/").status_code == 200

    def test_ready_returns_200_when_db_and_model_available(self, client):
        response = client.get("/ready")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["status"] == "ready"
        checks = body["checks"]
        assert checks["database"] == {"ok": True, "required": True, "error": None}
        assert checks["model"] == {"ok": True, "required": True, "error": None}
        assert checks["rag_index"]["ok"] is True
        assert checks["rag_index"]["required"] is False
        assert checks["rag_index"]["disabled"] is True
        assert checks["llm"]["ok"] is True
        assert checks["llm"]["required"] is False
        assert checks["llm"]["disabled"] is True

    def test_ready_returns_503_when_model_not_loaded(self, client, monkeypatch):
        monkeypatch.setattr(main_module, "is_model_loaded", lambda: False)
        response = client.get("/ready")
        assert response.status_code == 503
        body = response.json()
        assert body["status"] == "not_ready"
        assert body["checks"]["database"]["ok"] is True
        assert body["checks"]["model"] == {
            "ok": False,
            "required": True,
            "error": "ML model is not loaded",
        }

    def test_ready_returns_503_when_database_unavailable(self, client, monkeypatch):
        class BrokenEngine:
            def connect(self):
                raise RuntimeError("database down")

        monkeypatch.setattr(main_module, "engine", BrokenEngine())
        response = client.get("/ready")
        assert response.status_code == 503
        body = response.json()
        assert body["status"] == "not_ready"
        assert body["checks"]["database"] == {
            "ok": False,
            "required": True,
            "error": "Database connection failed",
        }
        assert body["checks"]["model"]["ok"] is True

    def test_ready_requires_rag_index_when_enabled(self, client, monkeypatch, tmp_path):
        monkeypatch.setattr(settings, "RAG_ENABLED", True)
        monkeypatch.setattr(settings, "RAG_INDEX_DIR", str(tmp_path / "missing_index"))

        failed = client.get("/ready")
        assert failed.status_code == 503
        rag_check = failed.json()["checks"]["rag_index"]
        assert rag_check["ok"] is False
        assert rag_check["required"] is True
        assert "directory not found" in rag_check["error"]

        valid_dir = tmp_path / "valid_index"
        valid_dir.mkdir()
        (valid_dir / "index.faiss").write_bytes(b"x")
        (valid_dir / "index.pkl").write_bytes(b"x")
        write_index_metadata(
            valid_dir,
            {
                "schema_version": 1,
                "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
                "chunk_count": 42,
                "document_count": 2,
                "built_at": "2026-01-01T00:00:00+00:00",
                "sources": [{"source": "test", "chunk_count": 42}],
            },
        )
        monkeypatch.setattr(settings, "RAG_INDEX_DIR", str(valid_dir))

        ready = client.get("/ready")
        assert ready.status_code == 200, ready.text
        assert ready.json()["checks"]["rag_index"]["ok"] is True
        assert ready.json()["checks"]["rag_index"]["chunk_count"] == 42

    def test_ready_requires_llm_provider_when_enabled(self, client, monkeypatch):
        monkeypatch.setattr(settings, "LLM_ENABLED", True)

        failed = client.get("/ready")
        assert failed.status_code == 503
        llm_check = failed.json()["checks"]["llm"]
        assert llm_check["ok"] is False
        assert llm_check["required"] is True
        assert "No LLM provider configured" in llm_check["error"]

        monkeypatch.setenv("GROQ_API_KEY", "unit-test-dummy-key")
        ready = client.get("/ready")
        assert ready.status_code == 200, ready.text
        assert ready.json()["checks"]["llm"] == {
            "ok": True,
            "required": True,
            "error": None,
        }

    def test_database_operational_error_returns_503(self, client, auth_headers):
        from sqlalchemy.exc import OperationalError

        class BrokenDB:
            def query(self, *_args, **_kwargs):
                raise OperationalError("SELECT ...", {}, Exception("database down"))

        def broken_db():
            yield BrokenDB()

        app = main_module.app
        app.dependency_overrides[get_db] = broken_db
        try:
            response = client.get("/chat/sessions", headers=auth_headers)
        finally:
            app.dependency_overrides.pop(get_db, None)

        assert response.status_code == 503
        assert response.json()["detail"] == "Database unavailable. Please try again later."

    def test_database_unavailable_handler_direct(self):
        import asyncio
        from sqlalchemy.exc import OperationalError

        request = SimpleNamespace(
            method="GET", url=SimpleNamespace(path="/predict/history")
        )
        exc = OperationalError("SELECT 1", {}, Exception("down"))
        response = asyncio.run(
            main_module.database_unavailable_handler(request, exc)
        )
        assert response.status_code == 503
        assert (
            json.loads(response.body)["detail"]
            == "Database unavailable. Please try again later."
        )


class TestSqliteStats:
    def _ensure_schema(self, client):
        # The client fixture creates the isolated SQLite schema.
        assert client.get("/health").status_code == 200

    def test_no_history_message(self, client):
        self._ensure_schema(client)
        stats = get_historical_stats("escherichia coli")
        assert "No historical cases for 'escherichia coli'" in stats
        assert "local database yet" in stats

    def test_counts_are_case_insensitive_and_filtered_by_species(self, client):
        self._ensure_schema(client)
        db = SessionLocal()
        try:
            db.add_all(
                [
                    Prediction(
                        input_data={"Souches": "Escherichia coli"},
                        prediction="Resistant",
                        confidence=0.8,
                    ),
                    Prediction(
                        input_data={"Souches": "escherichia coli"},
                        prediction="Susceptible",
                        confidence=0.7,
                    ),
                    Prediction(
                        input_data={"Souches": "Klebsiella pneumoniae"},
                        prediction="Resistant",
                        confidence=0.9,
                    ),
                ]
            )
            db.commit()
        finally:
            db.close()

        stats = get_historical_stats("Escherichia coli")
        assert "2 recorded cases of Escherichia coli" in stats
        assert "50.0% predicted Resistant" in stats
        assert "50.0% predicted Susceptible" in stats
        assert "Klebsiella" not in stats

        # Lowercase query matches stored mixed-case species as well.
        lowercase_stats = get_historical_stats("escherichia coli")
        assert "2 recorded cases of escherichia coli" in lowercase_stats
        assert "50.0% predicted Resistant" in lowercase_stats

        kp_stats = get_historical_stats("Klebsiella pneumoniae")
        assert "1 recorded cases of Klebsiella pneumoniae" in kp_stats
        assert "100.0% predicted Resistant" in kp_stats
        assert "0.0% predicted Susceptible" in kp_stats

    def test_database_errors_return_graceful_fallback(self):
        class BrokenSession:
            def get_bind(self):
                raise RuntimeError("database unavailable")

        result = get_historical_stats("escherichia coli", db=BrokenSession())
        assert result == "Local statistics temporarily unavailable."
