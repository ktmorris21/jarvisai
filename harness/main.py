"""Sprint 0 health-only deployment; no device, database or inference access."""
from contextlib import asynccontextmanager
from fastapi import FastAPI
from .sprint2_probe import startup_probe

@asynccontextmanager
async def lifespan(app):
    await startup_probe()
    yield


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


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
