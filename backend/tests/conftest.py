import os
import tempfile
from pathlib import Path

# Configure the app for tests BEFORE importing it (env vars override backend/.env).
_tmp = Path(tempfile.mkdtemp(prefix="veristack-test-"))
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "DATABASE_URL": f"sqlite:///{_tmp / 'test.db'}",
        "AUTH_DISABLED": "true",
        "JOBS_EAGER": "true",
        "ARTIFACT_DIR": str(_tmp / "artifacts"),
        # Blank out anything a developer's local backend/.env might provide.
        "FEATURE_DATABASE_URL": "",
        "REDIS_URL": "",
        "SUPABASE_JWT_SECRET": "",
        "SUPABASE_URL": "",
        "CORS_ORIGINS": '["http://localhost:3000"]',
    }
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402,F401
from app.db import Base, get_engine, get_sessionmaker  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_db():
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def db():
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def seeded(db):
    from app.seed import seed

    return seed(db, customers=60, days=90)
