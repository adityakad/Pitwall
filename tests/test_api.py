from fastapi.testclient import TestClient

from pitwall import __version__
from pitwall.api import app

client = TestClient(app)


def test_health_returns_ok_and_version():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}
