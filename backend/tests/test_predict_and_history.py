import uuid

import pytest

from core.config import settings
from services.langchain_rag import AMROutput

HAS_MODEL = (settings.MODEL_PATH or "").endswith("model.pkl")
pytestmark = pytest.mark.skipif(
    not __import__("pathlib").Path(settings.MODEL_PATH).is_file(),
    reason="real model.pkl artifact is not available",
)


def _batch_payload(payload, species=None):
    return {
        **payload,
        "souches_list": species or ["Escherichia coli", "Klebsiella pneumoniae"],
    }


def test_single_prediction_persists_and_returns_full_result(client, auth_headers, prediction_payload):
    res = client.post(
        "/predict/",
        json={**prediction_payload, "souches": "E. coli"},
        headers=auth_headers,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["prediction"] in {"Resistant", "Susceptible"}
    assert 0.0 <= body["confidence"] <= 1.0
    assert len(body["antibiotic_predictions"]) == 15
    assert len(body["antibiotic_confidences"]) == 15
    assert body["explanation"]
    assert isinstance(body["top_features"], dict)
    assert body["sources"] == []

    history = client.get("/predict/history", headers=auth_headers)
    assert history.status_code == 200
    items = history.json()
    assert len(items) == 1
    assert items[0]["input_data"]["Souches"] == "escherichia coli"
    assert items[0]["antibiotic_predictions"] == body["antibiotic_predictions"]


def test_batch_prediction_persists_batch_and_latest_restores(client, auth_headers, prediction_payload):
    res = client.post(
        "/predict/batch",
        json=_batch_payload(prediction_payload),
        headers=auth_headers,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["batch_id"]
    assert set(body["results"].keys()) == {"escherichia coli", "klebsiella pneumoniae"}
    for result in body["results"].values():
        assert len(result["antibiotic_predictions"]) == 15
        assert len(result["antibiotic_confidences"]) == 15

    latest = client.get("/predict/history/latest", headers=auth_headers)
    assert latest.status_code == 200, latest.text
    latest_body = latest.json()
    assert latest_body["batch_id"] == body["batch_id"]
    assert latest_body["profile"] == {
        "diabetes": 0,
        "hypertension": 0,
        "hospital_before": 0,
        "age": 45,
        "gender": 1,
        "month": 6,
        "infection_freq": 1,
    }
    assert set(latest_body["results"].keys()) == {
        "escherichia coli",
        "klebsiella pneumoniae",
    }

    history = client.get("/predict/history?limit=10", headers=auth_headers)
    assert history.status_code == 200
    assert len(history.json()) == 2
    assert all(item["batch_id"] == body["batch_id"] for item in history.json())


def test_history_latest_returns_404_without_predictions(client, auth_headers):
    assert client.get("/predict/history/latest", headers=auth_headers).status_code == 404


def test_history_is_isolated_between_users(client, prediction_payload):
    users = []
    for name in ("alice", "bob"):
        client.post("/auth/signup", json={"username": name, "password": "secret12"})
        login = client.post("/auth/login", data={"username": name, "password": "secret12"})
        users.append({"Authorization": f"Bearer {login.json()['access_token']}"})

    res = client.post(
        "/predict/",
        json={**prediction_payload, "souches": "Escherichia coli"},
        headers=users[0],
    )
    assert res.status_code == 200, res.text

    assert len(client.get("/predict/history", headers=users[0]).json()) == 1
    assert client.get("/predict/history", headers=users[1]).json() == []
    assert client.get("/predict/history/latest", headers=users[1]).status_code == 404


def test_prediction_validation_errors(client, auth_headers, prediction_payload):
    bad_species = client.post(
        "/predict/",
        json={**prediction_payload, "souches": "Vibrio cholerae"},
        headers=auth_headers,
    )
    assert bad_species.status_code == 422

    bool_flag = client.post(
        "/predict/",
        json={**prediction_payload, "souches": "Escherichia coli", "diabetes": True},
        headers=auth_headers,
    )
    assert bool_flag.status_code == 422

    bad_batch = client.post(
        "/predict/batch",
        json=_batch_payload(prediction_payload, ["escherichia coli", "not-real"]),
        headers=auth_headers,
    )
    assert bad_batch.status_code == 422


def test_rag_sources_and_suggestions_are_returned_and_persisted(
    client, auth_headers, prediction_payload, monkeypatch
):
    monkeypatch.setattr(settings, "RAG_ENABLED", True)

    calls = {}

    def fake_generate_suggestions(**kwargs):
        calls.update(kwargs)
        return AMROutput(
            explanation="Grounded explanation",
            suggestions=["Meropenem (IPM)"],
            sources=["WHO — Antimicrobial resistance fact sheet (https://who.int)"],
        )

    import services.langchain_rag as rag_module

    monkeypatch.setattr(rag_module, "generate_suggestions", fake_generate_suggestions)

    res = client.post(
        "/predict/",
        json={**prediction_payload, "souches": "Klebsiella pneumoniae"},
        headers=auth_headers,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["explanation"] == "Grounded explanation"
    assert body["suggestions"] == ["Meropenem (IPM)"]
    assert body["sources"] == ["WHO — Antimicrobial resistance fact sheet (https://who.int)"]
    assert calls["species"] == "klebsiella pneumoniae"

    item = client.get("/predict/history", headers=auth_headers).json()[0]
    assert item["sources"] == body["sources"]
    assert item["suggestions"] == body["suggestions"]


def test_rag_failure_returns_honest_fallback(
    client, auth_headers, prediction_payload, monkeypatch
):
    monkeypatch.setattr(settings, "RAG_ENABLED", True)

    import services.langchain_rag as rag_module

    def failing_generate_suggestions(**kwargs):
        raise RuntimeError("index unavailable")

    monkeypatch.setattr(rag_module, "generate_suggestions", failing_generate_suggestions)

    res = client.post(
        "/predict/",
        json={**prediction_payload, "souches": "Escherichia coli"},
        headers=auth_headers,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert "unavailable" in body["explanation"].lower()
    assert body["suggestions"] == []
    assert body["sources"] == []


def test_prediction_requires_authentication(client, prediction_payload):
    res = client.post(
        "/predict/",
        json={**prediction_payload, "souches": "Escherichia coli"},
    )
    assert res.status_code == 401
    res = client.post("/predict/batch", json=_batch_payload(prediction_payload))
    assert res.status_code == 401


def test_history_limit_validation(client, auth_headers):
    assert client.get("/predict/history?limit=0", headers=auth_headers).status_code == 422
    assert client.get("/predict/history?limit=500", headers=auth_headers).status_code == 422
    assert uuid.uuid4()  # keep uuid import used for clarity in future expansions
