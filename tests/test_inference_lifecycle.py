import json
import httpx
from fastapi.testclient import TestClient
from harness.sprint1 import create_app

def test_offline_and_recovery_preserve_diagnostics(tmp_path):
    available = True
    def upstream(request):
        if not available:
            raise httpx.ConnectError("simulated offline")
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data":[{"id":"test-model"}]})
        return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"Ready"},"finish_reason":null}]}\n\ndata: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')
    token = "test-operator-" + "x"*32
    headers = {"Authorization":"Bearer "+token}
    with TestClient(create_app(token=token,model="test-model",transport=httpx.MockTransport(upstream),event_db=tmp_path/"events.sqlite")) as c:
        def status():
            return c.get("/api/status",headers=headers).json()
        before=status()
        assert before["inference"]=="ready"
        available=False
        assert c.get("/health").json()["database"] is True
        offline=status()
        assert offline["inference"]=="unavailable" and offline["last_command_id"]==before["last_command_id"]
        r=c.post("/api/chat",headers=headers,json={"message":"test"})
        events=[json.loads(x[6:]) for x in r.text.splitlines() if x.startswith("data: ")]
        assert events[-1]["type"]=="error"
        assert not any(x["type"]=="tool_result" for x in events)
        available=True
        after=status()
        assert after["inference"]=="ready" and after["last_command_id"]==before["last_command_id"]
        assert '"type": "done"' in c.post("/api/chat",headers=headers,json={"message":"test"}).text
