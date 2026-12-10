"""Sprint 0 health-only deployment; no device, database or inference access."""
from fastapi import FastAPI

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "jarvis-ai",
        "phase": "sprint-0-isolation",
        "body_control": False,
        "inference": False,
        "database": False,
    }
