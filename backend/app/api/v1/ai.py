from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.ai import adapter
from app.core.security import current_user
from app.db.connection import connect
from app.services.inspection import alert_facts

router = APIRouter(prefix="/ai", tags=["AI 运维"])


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    alert_id: (Annotated[int, Field(gt=0, le=2**63-1)] |
               Annotated[str, Field(pattern=r"^(alert-)?[0-9]{1,19}$")])


@router.post("/analyze", summary="只读分析告警")
def analyze(request: Request, data: AnalysisRequest | None = None):
    rid = str(uuid4())

    def error(status, code, message):
        return JSONResponse(status_code=status, content={
            "request_id": rid, "code": code, "message": message, "detail": message,
        })

    config = adapter.settings()
    if not config:
        return error(503, "AI_DISABLED", "AI 告警分析尚未启用")
    if data is None:
        return error(400, "INVALID_ALERT", "请提供告警编号")
    alert_id = int(str(data.alert_id).removeprefix("alert-"))
    if not 0 < alert_id < 2**63:
        return error(400, "INVALID_ALERT", "告警编号不合法")
    # Commit the request record before I/O, and never hold a DB lock during inference.
    with connect() as db:
        user = current_user(db, request)
        if not user:
            return error(401, "UNAUTHENTICATED", "请重新登录")
        if user["role"] != "admin" or request.headers.get("X-OpsCenter") != "1":
            return error(403, "FORBIDDEN", "仅管理员可在平台发起模型分析")
        incident = db.execute("""
            SELECT asset_id,metric,threshold,observed,hits,state,last_hit,triggered_at,version
            FROM alert_overview WHERE id=%s
        """, (alert_id,)).fetchone()
        if not incident:
            return error(404, "NOT_FOUND", "告警不存在")
        db.execute("SELECT pg_advisory_xact_lock(6282051)")
        if db.execute("""
            SELECT 1 FROM analysis_requests WHERE actor_id=%s
            AND (created_at > now() - interval '10 seconds'
                 OR (finished_at IS NULL AND created_at > now() - interval '1 minute'))
        """, (user["id"],)).fetchone():
            return error(429, "RATE_LIMITED", "请稍后再发起分析")
        facts = alert_facts(db, incident)
        db.execute("""
            INSERT INTO analysis_requests(request_id,actor_id,alert_id,model,outcome)
            VALUES (%s,%s,%s,%s,'分析中')
        """, (rid, user["id"], alert_id, config.model))
    try:
        output = adapter.analyze(config, facts)
        outcome = "已完成"
        result = dict(request_id=rid, model=config.model, version=incident["version"],
                      last_hit=incident["last_hit"], **output)
    except TimeoutError:
        outcome = "模型超时"
        result = error(504, "MODEL_TIMEOUT", "模型响应超时，仍可继续人工处理")
    except (adapter.InvalidResponse, OSError):
        outcome = "模型响应无效或不可用"
        result = error(502, "MODEL_ERROR", "未获得有效分析结果，仍可继续人工处理")
    with connect() as db:
        db.execute("UPDATE analysis_requests SET outcome=%s,finished_at=now() WHERE request_id=%s",
                   (outcome, rid))
        active = current_user(db, request)
        if not active or active["id"] != user["id"] or active["role"] != "admin":
            return error(403, "FORBIDDEN", "会话或权限已经变化")
    return result
