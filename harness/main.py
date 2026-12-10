"""Health-only baseline; opt-in authenticated cloud simulator."""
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


# No console or DB access until the operator configures all required settings.
from .sprint2_cloud import configured, create_cloud_app
if configured():
    app = create_cloud_app()
