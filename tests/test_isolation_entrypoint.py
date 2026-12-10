from fastapi.testclient import TestClient

from harness.main import app


def test_health_only():
    with TestClient(app) as client:
        assert client.get("/health").json() == {
            "status": "ok", "service": "jarvis-ai",
            "phase": "sprint-0-isolation", "body_control": False,
            "inference": False, "database": False,
        }
        for path in ("/", "/docs", "/openapi.json", "/state", "/goals", "/tools"):
            assert client.get(path).status_code == 404
        assert client.post("/health").status_code == 405
        assert {route.path for route in app.routes} == {"/health"}
