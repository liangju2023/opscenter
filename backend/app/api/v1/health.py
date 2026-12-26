from fastapi import APIRouter, Response

from app.db.health import database_ready

router = APIRouter(tags=["服务状态"])


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/ready", responses={503: {"description": "数据库未就绪"}})
def readiness(response: Response):
    ready = database_ready()
    if not ready:
        response.status_code = 503
    return {"status": "ok" if ready else "unavailable", "database": ready}
