import asyncio
from fastapi import FastAPI
from fastapi.testclient import TestClient
from harness.sprint2_cloud import OperatorIngress, configured, MAX_BODY

TOKEN = "test-operator-token-not-a-real-secret-000"
HEADERS = {"Authorization":"Bearer "+TOKEN}

def test_cloud_ingress():
    app = FastAPI()
    @app.post("/api/chat")
    async def chat(body: dict):
        return body
    app.add_middleware(OperatorIngress, token=TOKEN)
    with TestClient(app) as c:
        assert c.post("/api/chat", content=b"x"*(MAX_BODY+1)).status_code == 401
        assert c.post("/api/chat", headers=HEADERS, content=b"x"*(MAX_BODY+1)).status_code == 413
        assert c.post("/api/chat", headers={**HEADERS,"Sec-Fetch-Site":"cross-site"}, json={}).status_code == 403
        assert c.post("/api/chat", headers=HEADERS, content=b"x").status_code == 415
        assert c.post("/api/chat", headers=HEADERS, json={"message":"hello"}).json() == {"message":"hello"}
        assert c.post("/api/other", headers=HEADERS, json={}).status_code == 405
        assert any(c.post("/api/chat", headers=HEADERS,json={}).status_code == 429 for _ in range(40))

def test_cloud_config_fails_closed(monkeypatch):
    for k,v in {
        "JARVIS_CLOUD_CONSOLE":"1","JARVIS_OPERATOR_TOKEN":TOKEN,
        "JARVIS_INFERENCE_API_KEY":"distinct-test-key",
        "JARVIS_INFERENCE_BASE_URL":"https://example.invalid/v1",
        "JARVIS_SIM_DATABASE_URL":"test-db","JARVIS_MODEL":"test-model"
    }.items():
        monkeypatch.setenv(k,v)
    assert configured()
    monkeypatch.setenv("JARVIS_OPERATOR_TOKEN","")
    assert not configured()
    monkeypatch.setenv("JARVIS_OPERATOR_TOKEN",TOKEN)
    monkeypatch.setenv("JARVIS_INFERENCE_API_KEY",TOKEN)
    assert not configured()
