import psycopg
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi import FastAPI

from app.api.v1 import accounts, ai, health

app = FastAPI(
    title="OpsCenter",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)
app.include_router(health.router, prefix="/api/v1")
app.include_router(ai.router, prefix="/api/v1")

app.include_router(accounts.router, prefix="/api/v1")


@app.exception_handler(RequestValidationError)
async def invalid_input(request, exc):
    # Validation errors must never echo passwords or setup codes.
    return JSONResponse(status_code=422, content={"detail": "输入格式不正确，请检查各项内容"})


@app.exception_handler(psycopg.Error)
async def database_failure(request, exc):
    return JSONResponse(status_code=503, content={"detail": "数据库暂不可用，请稍后重试"})
