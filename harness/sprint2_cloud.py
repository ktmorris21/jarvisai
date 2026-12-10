"""Single-operator cloud simulator ingress; no physical body routes."""
import asyncio
import hmac
import os
from time import monotonic
from urllib.parse import urlsplit
from starlette.responses import JSONResponse

MAX_BODY = 256 * 1024
MAX_REQUESTS = 30
REFILL = 2.0


class OperatorIngress:
    """Authorize before parsing; bound request size and authenticated request rate."""
    def __init__(self, app, token):
        self.app = app
        self.token = ("Bearer " + token).encode()
        self.capacity = float(MAX_REQUESTS)
        self.updated = monotonic()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        if not path.startswith("/api/"):
            return await self.app(scope, receive, send)
        headers = scope.get("headers", [])
        def values(name):
            return [v for k, v in headers if k == name]
        async def reject(status, detail):
            await JSONResponse({"detail": detail}, status_code=status,
                               headers={"Cache-Control": "no-store",
                                        "X-Content-Type-Options": "nosniff"})(scope, receive, send)
        supplied = values(b"authorization")
        if len(supplied) != 1 or not hmac.compare_digest(supplied[0], self.token):
            return await reject(401, "Operator authentication required")
        if b"cross-site" in values(b"sec-fetch-site"):
            return await reject(403, "Cross-site request rejected")
        now = monotonic()
        self.capacity = min(MAX_REQUESTS, self.capacity + (now-self.updated)*REFILL)
        self.updated = now
        if self.capacity < 1:
            return await reject(429, "Operator request rate exceeded")
        self.capacity -= 1
        lengths = values(b"content-length")
        if lengths:
            try:
                if len(lengths) != 1 or not lengths[0].isdigit():
                    raise ValueError
                if int(lengths[0]) > MAX_BODY:
                    return await reject(413, "Request body too large")
            except ValueError:
                return await reject(400, "Invalid content length")
        if scope["method"] != "POST":
            return await self.app(scope, receive, send)
        if path not in ("/api/chat", "/api/admin/profile", "/api/admin/events/delete", "/api/admin/memory/delete"):
            return await reject(405, "Method not allowed")
        if not any(v.split(b";", 1)[0].strip().lower() == b"application/json"
                   for v in values(b"content-type")):
            return await reject(415, "JSON required")
        body = bytearray()
        try:
            async with asyncio.timeout(10):
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    chunk = message.get("body", b"")
                    if len(body) + len(chunk) > MAX_BODY:
                        return await reject(413, "Request body too large")
                    body.extend(chunk)
                    if not message.get("more_body", False):
                        break
        except TimeoutError:
            return await reject(408, "Request body timeout")
        first = True
        async def replay():
            nonlocal first
            if first:
                first = False
                return {"type":"http.request", "body":bytes(body), "more_body":False}
            return await receive()
        await self.app(scope, replay, send)


def configured():
    """Fail closed unless cloud mode and independent credentials are configured."""
    if os.getenv("JARVIS_CLOUD_CONSOLE") != "1":
        return False
    token = os.getenv("JARVIS_OPERATOR_TOKEN", "")
    key = os.getenv("JARVIS_INFERENCE_API_KEY", "")
    if len(token) < 32 or not key or hmac.compare_digest(token.encode(), key.encode()):
        return False
    if not os.getenv("JARVIS_MODEL") or not os.getenv("JARVIS_SIM_DATABASE_URL"):
        return False
    try:
        url = urlsplit(os.getenv("JARVIS_INFERENCE_BASE_URL", ""))
        return (url.scheme == "https" and bool(url.hostname) and url.username is None
                and url.password is None and not url.query and not url.fragment
                and url.path.rstrip("/").endswith("/v1"))
    except ValueError:
        return False


def create_cloud_app():
    from .sprint1 import create_app
    token = os.environ["JARVIS_OPERATOR_TOKEN"]
    app = create_app(token=token)
    app.add_middleware(OperatorIngress, token=token)
    return app
