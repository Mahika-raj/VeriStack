import time

import jwt
import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.main import app

SECRET = "test-secret-that-is-at-least-32-bytes-long!!"


@pytest.fixture
def auth_on(client):
    settings = Settings(
        environment="test",
        database_url="sqlite://",
        auth_disabled=False,
        supabase_jwt_secret=SECRET,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    return client


def _token(**overrides):
    claims = {
        "sub": "user-123",
        "email": "a@example.com",
        "aud": "authenticated",
        "role": "authenticated",
        "exp": int(time.time()) + 300,
    }
    claims.update(overrides)
    key = claims.pop("_key", SECRET)
    alg = claims.pop("_alg", "HS256")
    return jwt.encode(claims, key, algorithm=alg)


def test_health_is_public(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_security_headers(client):
    r = client.get("/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"


def test_missing_token_rejected(auth_on):
    assert auth_on.get("/api/feature-sets").status_code == 401


def test_valid_token_accepted(auth_on):
    r = auth_on.get("/api/me", headers={"Authorization": f"Bearer {_token()}"})
    assert r.status_code == 200
    assert r.json()["id"] == "user-123"


@pytest.mark.parametrize(
    "token",
    [
        lambda: _token(_key="wrong-secret-wrong-secret-wrong-secret!!"),
        lambda: _token(exp=int(time.time()) - 3600),
        lambda: _token(aud="someone-else"),
        lambda: _token(role="anon"),
        lambda: jwt.encode({"sub": "x", "aud": "authenticated", "exp": int(time.time()) + 60},
                           None, algorithm="none"),
        lambda: "not-a-jwt",
    ],
    ids=["bad-signature", "expired", "wrong-audience", "anon-role", "alg-none", "garbage"],
)
def test_bad_tokens_rejected(auth_on, token):
    r = auth_on.get("/api/me", headers={"Authorization": f"Bearer {token()}"})
    assert r.status_code == 401


def test_production_refuses_disabled_auth():
    with pytest.raises(ValidationError, match="AUTH_DISABLED"):
        Settings(environment="production", database_url="sqlite://", auth_disabled=True)


def test_production_refuses_wildcard_cors():
    with pytest.raises(ValidationError, match="CORS"):
        Settings(
            environment="production",
            database_url="sqlite://",
            auth_disabled=False,
            supabase_jwt_secret=SECRET,
            cors_origins=["*"],
        )


def test_auth_requires_key_unless_disabled():
    with pytest.raises(ValidationError, match="SUPABASE_JWT_SECRET"):
        Settings(environment="development", database_url="sqlite://", auth_disabled=False)


def test_input_validation(client):
    r = client.post("/api/feature-sets", json={"name": "Bad Name!", "entity_type": "customer"})
    assert r.status_code == 422
    r = client.post("/api/predict", json={"entity_id": "x' OR 1=1 --"})
    assert r.status_code == 422


def test_unsafe_feature_sql_rejected_via_api(client):
    fs = client.post("/api/feature-sets", json={"name": "c", "entity_type": "customer"}).json()
    r = client.post(
        f"/api/feature-sets/{fs['id']}/features",
        json={"name": "evil", "sql_template": "SELECT entity_id, 1 AS value FROM models "
                                              "WHERE created_at <= :as_of"},
    )
    assert r.status_code == 422
    assert "internal" in r.json()["detail"]


def test_demo_seed_disabled_in_production(client):
    settings = Settings(
        environment="production",
        database_url="sqlite://",
        auth_disabled=False,
        supabase_jwt_secret=SECRET,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    r = client.post("/api/demo/seed", headers={"Authorization": f"Bearer {_token()}"})
    assert r.status_code == 403
