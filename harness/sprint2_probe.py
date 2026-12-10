"""Opt-in, bounded startup connectivity probe; no new HTTP routes."""
import asyncio
import logging
import os
from urllib.parse import urlsplit
from time import perf_counter
import httpx
from .sprint1_provider import OpenAICompatibleProvider, ProviderError

log = logging.getLogger("uvicorn.error")


async def probe(endpoint, model, key, transport=None):
    """Return fixed stage labels only, never raw response, headers or credentials."""
    if not endpoint or not model or not key:
        return "missing_config"
    try:
        url = urlsplit(endpoint)
        if (url.scheme != "https" or not url.hostname or url.username is not None
                or url.password is not None or url.query or url.fragment
                or not url.path.rstrip("/").endswith("/v1")):
            return "invalid_endpoint"
        async with asyncio.timeout(20):
            async with httpx.AsyncClient(
                base_url=endpoint.rstrip("/") + "/",
                headers={"Authorization": "Bearer " + key},
                follow_redirects=False, trust_env=False,
                timeout=httpx.Timeout(12, connect=5), transport=transport
            ) as client:
                # No credentials or content logged; verify the configured model.
                provider = OpenAICompatibleProvider(client)
                if model not in await provider.list_models():
                    return "model_not_listed"
                content = []
                complete = False
                async for event in provider.stream_chat({
                    "model": model,
                    "messages": [{"role": "user", "content": "Reply with exactly JARVIS_READY"}],
                    "max_tokens": 128, "temperature": 0, "stream": True
                }):
                    if event["type"] == "content":
                        content.append(event["text"])
                    elif event["type"] == "done":
                        complete = event.get("finish_reason") == "stop"
                return "passed" if complete and "".join(content).strip() == "JARVIS_READY" else "unexpected_output"
    except (ProviderError, TimeoutError, httpx.HTTPError, ValueError):
        return "unavailable"


async def startup_probe():
    if os.getenv("JARVIS_INFERENCE_STARTUP_PROBE") != "1":
        return
    start = perf_counter()
    status = await probe(os.getenv("JARVIS_INFERENCE_BASE_URL"),
                         os.getenv("JARVIS_MODEL"),
                         os.getenv("JARVIS_INFERENCE_API_KEY"))
    log.info("jarvis_inference_startup_probe=%s elapsed_ms=%d", status,
             round((perf_counter()-start)*1000))
