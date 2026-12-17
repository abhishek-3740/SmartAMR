"""Chat API tests with mocked LLM calls (no network) and real SQLite persistence."""

from datetime import datetime
from types import SimpleNamespace
import uuid

import pytest

from db.database import SessionLocal
from models.chat_history import ChatMessage as ChatMessageModel, ChatSession
from routes.chat import _load_history_from_db
from services.chatbot import generate_session_title


def _headers_for_new_user(client):
    username = f"chat_{uuid.uuid4().hex[:10]}"
    password = "secret12"
    signup = client.post(
        "/auth/signup", json={"username": username, "password": password}
    )
    assert signup.status_code == 200, signup.text
    login = client.post(
        "/auth/login", data={"username": username, "password": password}
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _count_rows(model):
    db = SessionLocal()
    try:
        return db.query(model).count()
    finally:
        db.close()


@pytest.fixture
def llm_mocks(monkeypatch):
    """Mock the chatbot functions imported into routes.chat."""
    import routes.chat as chat_routes

    calls = {"opening": [], "reply": []}

    def fake_opening(prediction_context):
        calls["opening"].append(prediction_context)
        return "Mocked opening summary"

    def fake_reply(message, history, prediction_context=None):
        calls["reply"].append(
            {
                "message": message,
                "history": list(history),
                "prediction_context": prediction_context,
            }
        )
        return f"Mocked reply to: {message}"

    monkeypatch.setattr(chat_routes, "get_opening_message", fake_opening)
    monkeypatch.setattr(chat_routes, "chat_reply", fake_reply)
    monkeypatch.setattr(
        chat_routes, "generate_session_title", lambda ctx: "Mocked Session Title"
    )
    return calls


def _start_session(client, headers, prediction_context):
    response = client.post(
        "/chat/start",
        json={"prediction_context": prediction_context},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


class TestChatAuthAndValidation:
    def test_chat_endpoints_require_authentication(self, client):
        assert client.post("/chat/start", json={}).status_code == 401
        assert client.post("/chat/message", json={}).status_code == 401
        assert client.get("/chat/sessions").status_code == 401
        assert client.get("/chat/sessions/1").status_code == 401
        assert client.delete("/chat/sessions/1").status_code == 401

    @pytest.mark.parametrize(
        "context",
        [
            None,
            {},
            {"results": {}},
            {"results": []},
            {"results": "not-an-object"},
            {"results": {"escherichia coli": "not-an-object"}},
            {"results": {"escherichia coli": None}},
        ],
    )
    def test_start_rejects_invalid_prediction_context(
        self, client, auth_headers, llm_mocks, context
    ):
        payload = {} if context is None else {"prediction_context": context}
        response = client.post("/chat/start", json=payload, headers=auth_headers)
        assert response.status_code == 400, response.text
        assert client.get("/chat/sessions", headers=auth_headers).json()["sessions"] == []
        assert _count_rows(ChatSession) == 0
        assert llm_mocks["opening"] == []

    def test_start_returns_503_and_persists_nothing_when_llm_fails(
        self, client, auth_headers, prediction_context, monkeypatch
    ):
        import routes.chat as chat_routes

        def failing_opening(_context):
            raise RuntimeError("provider unavailable")

        monkeypatch.setattr(chat_routes, "get_opening_message", failing_opening)

        response = client.post(
            "/chat/start",
            json={"prediction_context": prediction_context},
            headers=auth_headers,
        )
        assert response.status_code == 503
        assert "Chat service unavailable" in response.json()["detail"]
        assert client.get("/chat/sessions", headers=auth_headers).json()["sessions"] == []
        assert _count_rows(ChatSession) == 0
        assert _count_rows(ChatMessageModel) == 0


class TestChatFlow:
    def test_start_persists_session_and_opening_message(
        self, client, auth_headers, prediction_context, llm_mocks
    ):
        body = _start_session(client, auth_headers, prediction_context)

        assert isinstance(body["session_id"], int)
        assert body["reply"] == "Mocked opening summary"
        assert body["history"] == [
            {"role": "assistant", "content": "Mocked opening summary"}
        ]
        assert len(llm_mocks["opening"]) == 1
        assert llm_mocks["opening"][0] == prediction_context

        sessions = client.get("/chat/sessions", headers=auth_headers).json()["sessions"]
        assert len(sessions) == 1
        assert sessions[0]["id"] == body["session_id"]
        assert sessions[0]["title"] == "Mocked Session Title"

        history = client.get(
            f"/chat/sessions/{body['session_id']}", headers=auth_headers
        )
        assert history.status_code == 200
        history_body = history.json()
        assert history_body["session_id"] == body["session_id"]
        assert history_body["history"] == body["history"]
        assert history_body["reply"] == "Mocked opening summary"

        assert _count_rows(ChatSession) == 1
        assert _count_rows(ChatMessageModel) == 1

    def test_message_validation_errors(
        self, client, auth_headers, prediction_context, llm_mocks
    ):
        session_id = _start_session(client, auth_headers, prediction_context)["session_id"]

        blank = client.post(
            "/chat/message",
            json={"session_id": session_id, "message": "   "},
            headers=auth_headers,
        )
        assert blank.status_code == 400
        assert "Message cannot be empty" in blank.json()["detail"]

        missing_session = client.post(
            "/chat/message",
            json={"message": "Hello"},
            headers=auth_headers,
        )
        assert missing_session.status_code == 400
        assert "session_id is required" in missing_session.json()["detail"]

        unknown_session = client.post(
            "/chat/message",
            json={"session_id": 999999, "message": "Hello"},
            headers=auth_headers,
        )
        assert unknown_session.status_code == 404

        too_long = client.post(
            "/chat/message",
            json={"session_id": session_id, "message": "x" * 4001},
            headers=auth_headers,
        )
        assert too_long.status_code == 422

        # No failed request added any message to the session.
        assert llm_mocks["reply"] == []
        history = client.get(
            f"/chat/sessions/{session_id}", headers=auth_headers
        ).json()["history"]
        assert len(history) == 1

    def test_messages_use_persisted_history_and_are_returned_in_order(
        self, client, auth_headers, prediction_context, llm_mocks
    ):
        session_id = _start_session(client, auth_headers, prediction_context)["session_id"]

        first = client.post(
            "/chat/message",
            json={"session_id": session_id, "message": "  What about meropenem?  "},
            headers=auth_headers,
        )
        assert first.status_code == 200, first.text
        first_body = first.json()
        assert first_body["session_id"] == session_id
        assert first_body["reply"] == "Mocked reply to: What about meropenem?"
        assert first_body["history"] == [
            {"role": "assistant", "content": "Mocked opening summary"},
            {"role": "user", "content": "What about meropenem?"},
            {"role": "assistant", "content": "Mocked reply to: What about meropenem?"},
        ]

        # The route must pass the stored history + stored prediction context.
        call = llm_mocks["reply"][0]
        assert call["message"] == "What about meropenem?"  # trimmed
        assert call["history"] == [
            {"role": "assistant", "content": "Mocked opening summary"}
        ]
        assert call["prediction_context"] == prediction_context

        second = client.post(
            "/chat/message",
            json={"session_id": session_id, "message": "And resistance mechanisms?"},
            headers=auth_headers,
        )
        assert second.status_code == 200, second.text
        second_body = second.json()
        expected_history = [
            {"role": "assistant", "content": "Mocked opening summary"},
            {"role": "user", "content": "What about meropenem?"},
            {"role": "assistant", "content": "Mocked reply to: What about meropenem?"},
            {"role": "user", "content": "And resistance mechanisms?"},
            {"role": "assistant", "content": "Mocked reply to: And resistance mechanisms?"},
        ]
        assert second_body["history"] == expected_history
        assert llm_mocks["reply"][1]["history"] == expected_history[:3]

        # Reload from DB: order must be preserved (same server timestamp tie
        # broken by message id).
        reloaded = client.get(
            f"/chat/sessions/{session_id}", headers=auth_headers
        ).json()
        assert reloaded["history"] == expected_history
        assert reloaded["reply"] == expected_history[-1]["content"]
        assert _count_rows(ChatMessageModel) == 5

    def test_history_sorting_tie_breaks_on_message_id(self):
        timestamp = datetime(2026, 1, 2, 3, 4, 5)
        # Deliberately supply relationship order out of sequence.
        session = SimpleNamespace(
            messages=[
                SimpleNamespace(role="assistant", content="second", created_at=timestamp, id=2),
                SimpleNamespace(role="user", content="first", created_at=timestamp, id=1),
                SimpleNamespace(role="user", content="undated", created_at=None, id=0),
            ]
        )
        assert _load_history_from_db(session) == [
            {"role": "user", "content": "first"},
            {"role": "assistant", "content": "second"},
            {"role": "user", "content": "undated"},
        ]

    def test_message_llm_failure_returns_503_and_does_not_persist(
        self, client, auth_headers, prediction_context, llm_mocks, monkeypatch
    ):
        import routes.chat as chat_routes

        session_id = _start_session(client, auth_headers, prediction_context)["session_id"]

        def failing_reply(*_args, **_kwargs):
            raise RuntimeError("LLM provider down")

        monkeypatch.setattr(chat_routes, "chat_reply", failing_reply)
        response = client.post(
            "/chat/message",
            json={"session_id": session_id, "message": "Should fail"},
            headers=auth_headers,
        )
        assert response.status_code == 503
        assert "Chat service unavailable" in response.json()["detail"]

        # Only the opening assistant message remains persisted.
        history = client.get(
            f"/chat/sessions/{session_id}", headers=auth_headers
        ).json()["history"]
        assert history == [{"role": "assistant", "content": "Mocked opening summary"}]
        assert _count_rows(ChatMessageModel) == 1


class TestChatIsolationAndDeletion:
    def test_users_cannot_access_each_others_sessions(
        self, client, prediction_context, llm_mocks
    ):
        owner_headers = _headers_for_new_user(client)
        other_headers = _headers_for_new_user(client)
        session_id = _start_session(client, owner_headers, prediction_context)["session_id"]

        assert client.get("/chat/sessions", headers=other_headers).json()["sessions"] == []
        assert (
            client.get(f"/chat/sessions/{session_id}", headers=other_headers).status_code
            == 404
        )
        assert (
            client.post(
                "/chat/message",
                json={"session_id": session_id, "message": "Hi"},
                headers=other_headers,
            ).status_code
            == 404
        )
        assert (
            client.delete(
                f"/chat/sessions/{session_id}", headers=other_headers
            ).status_code
            == 404
        )

        # Owner still has the untouched session.
        assert (
            client.get(f"/chat/sessions/{session_id}", headers=owner_headers).status_code
            == 200
        )

    def test_delete_session_removes_related_messages_only(
        self, client, auth_headers, prediction_context, llm_mocks
    ):
        first_id = _start_session(client, auth_headers, prediction_context)["session_id"]
        client.post(
            "/chat/message",
            json={"session_id": first_id, "message": "Message in first session"},
            headers=auth_headers,
        )
        second_id = _start_session(client, auth_headers, prediction_context)["session_id"]
        client.post(
            "/chat/message",
            json={"session_id": second_id, "message": "Message in second session"},
            headers=auth_headers,
        )
        assert _count_rows(ChatSession) == 2
        assert _count_rows(ChatMessageModel) == 6

        deleted = client.delete(f"/chat/sessions/{first_id}", headers=auth_headers)
        assert deleted.status_code == 200
        assert deleted.json()["message"] == f"Session {first_id} deleted successfully."

        assert client.get(f"/chat/sessions/{first_id}", headers=auth_headers).status_code == 404
        sessions = client.get("/chat/sessions", headers=auth_headers).json()["sessions"]
        assert [s["id"] for s in sessions] == [second_id]

        db = SessionLocal()
        try:
            remaining_messages = db.query(ChatMessageModel).filter(
                ChatMessageModel.session_id == first_id
            ).count()
            second_messages = db.query(ChatMessageModel).filter(
                ChatMessageModel.session_id == second_id
            ).count()
        finally:
            db.close()
        assert remaining_messages == 0
        assert second_messages == 3
        assert _count_rows(ChatSession) == 1


def test_generate_session_title_uses_display_names(prediction_context):
    title = generate_session_title(prediction_context)
    assert "Escherichia coli" in title
    assert len(title) <= 200
    assert generate_session_title({"results": {}}) == "AMR Chat Session"
