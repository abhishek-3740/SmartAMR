def _signup(client, username="dr.smith", password="secret12"):
    return client.post("/auth/signup", json={"username": username, "password": password})


def _login(client, username="dr.smith", password="secret12"):
    return client.post("/auth/login", data={"username": username, "password": password})


def test_signup_login_and_protected_route(client):
    assert _signup(client).status_code == 200

    login = _login(client)
    assert login.status_code == 200
    body = login.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]

    headers = {"Authorization": f"Bearer {body['access_token']}"}
    latest = client.get("/predict/history/latest", headers=headers)
    assert latest.status_code == 404  # authenticated, simply no history yet


def test_duplicate_username_rejected(client):
    assert _signup(client).status_code == 200
    dup = _signup(client)
    assert dup.status_code == 400
    assert dup.json()["detail"] == "Username already exists"


def test_login_wrong_password_401(client):
    assert _signup(client).status_code == 200
    res = _login(client, password="wrongpass")
    assert res.status_code == 401
    assert res.json()["detail"] == "Invalid credentials"


def test_login_unknown_user_401(client):
    res = _login(client, username="nobody", password="secret12")
    assert res.status_code == 401


def test_protected_route_requires_token(client):
    assert client.get("/predict/history/latest").status_code == 401
    assert client.get("/chat/sessions").status_code == 401
    assert (
        client.get(
            "/predict/history",
            headers={"Authorization": "Bearer invalid.token.value"},
        ).status_code
        == 401
    )


def test_signup_validation_errors(client):
    # Password over bcrypt's 72-byte limit (multibyte characters).
    assert _signup(client, password="é" * 37).status_code == 422
    # Blank / too-short password.
    assert _signup(client, password="      ").status_code == 422
    assert _signup(client, password="12345").status_code == 422
    # Username too short.
    assert _signup(client, username="ab").status_code == 422


def test_username_trimmed_for_signup_and_login(client):
    assert _signup(client, username="  dr.who  ").status_code == 200
    assert _login(client, username="  dr.who  ").status_code == 200
    assert _login(client, username="dr.who").status_code == 200


def test_login_validation_returns_422(client):
    assert _signup(client).status_code == 200
    res = client.post(
        "/auth/login", data={"username": "dr.smith", "password": "123"}
    )
    assert res.status_code == 422


def test_password_from_other_user_cannot_login(client):
    assert _signup(client, username="alice", password="alicepass").status_code == 200
    assert _signup(client, username="bob", password="bobpass1").status_code == 200
    assert _login(client, username="alice", password="bobpass1").status_code == 401
    assert _login(client, username="alice", password="alicepass").status_code == 200
