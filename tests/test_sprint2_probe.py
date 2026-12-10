import asyncio
import httpx
from harness.sprint2_probe import probe

def test_probe_stream_and_model():
    def handler(request):
        assert request.headers["authorization"] == "Bearer test-only"
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data":[{"id":"test-model"}]})
        assert request.url.path == "/v1/chat/completions"
        return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"JARVIS_READY"},"finish_reason":null}]}\n\ndata: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')
    assert asyncio.run(probe("https://example.invalid/v1","test-model","test-only",httpx.MockTransport(handler))) == "passed"

def test_probe_rejects_invalid_config():
    assert asyncio.run(probe("http://example.invalid/v1","test-model","test-only")) == "invalid_endpoint"
    assert asyncio.run(probe("https://example.invalid/v1","test-model","")) == "missing_config"

def test_probe_failed_auth():
    assert asyncio.run(probe("https://example.invalid/v1","test-model","test-only",httpx.MockTransport(lambda r: httpx.Response(401)))) == "unavailable"
