from fastapi import FastAPI

from app.api.v1 import ai, health

app = FastAPI(
    title="OpsCenter",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)
app.include_router(health.router, prefix="/api/v1")
app.include_router(ai.router, prefix="/api/v1")
