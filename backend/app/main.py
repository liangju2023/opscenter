import psycopg
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi import FastAPI

from app.api.v1 import accounts, ai, alerts, assets, health, metrics, releases, security, ssh

from app.services.alerts import lifespan

app = FastAPI(
    lifespan=lifespan,
    title="OpsCenter",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)
app.include_router(health.router, prefix="/api/v1")
app.include_router(ai.router, prefix="/api/v1")

app.include_router(accounts.router, prefix="/api/v1")
app.include_router(alerts.router, prefix="/api/v1")
app.include_router(assets.router, prefix="/api/v1")
app.include_router(metrics.router, prefix="/api/v1")
app.include_router(releases.router, prefix="/api/v1")
app.include_router(security.router, prefix="/api/v1")
app.include_router(ssh.router, prefix="/api/v1")


@app.exception_handler(RequestValidationError)
async def invalid_input(request, exc):
    # Only expose fixed hints, never echo submitted values or secrets.
    if request.url.path == "/api/v1/releases/apps":
        hints = {
            "slug": "应用标识须以小写字母开头，仅含小写字母、数字或短横线，共 2 到 40 位",
            "repository": "请输入不含凭据、查询参数和片段的 HTTPS 仓库地址，需包含组织或用户及项目名",
        }
        for item in exc.errors():
            if item["loc"] and item["loc"][-1] in hints:
                return JSONResponse(status_code=422, content={"detail": hints[item["loc"][-1]]})
    if request.url.path.startswith("/api/v1/assets"):
        hints = {
            "ip": "请填写有效的 IPv4 或 IPv6 地址",
            "name": "资产名称不能为空，最多 96 个字符",
            "group_name": "分组名称限 1–48 个字符，不能使用“全部资产”",
        }
        for item in exc.errors():
            if item["loc"] and item["loc"][-1] in hints:
                return JSONResponse(status_code=422, content={"detail": hints[item["loc"][-1]]})
    return JSONResponse(status_code=422, content={"detail": "输入格式不正确，请检查各项内容"})


@app.exception_handler(psycopg.Error)
async def database_failure(request, exc):
    return JSONResponse(status_code=503, content={"detail": "数据库暂不可用，请稍后重试"})
