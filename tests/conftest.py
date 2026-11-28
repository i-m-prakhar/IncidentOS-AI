import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.storage import create_session_factory

@pytest.fixture
def client(tmp_path):
    factory = create_session_factory(f"sqlite:///{tmp_path}/test.sqlite3")
    app = create_app(session_factory=factory, engine="local")
    with TestClient(app) as c:
        yield c

@pytest.fixture
def headers():
    return {"X-API-Key": "local-dev-key", "X-Tenant-ID": "prakhar"}
