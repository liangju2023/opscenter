from uuid import uuid4

from fastapi import APIRouter
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/ai", tags=["AI 运维"])


@router.post("/analyze", status_code=503, summary="告警分析（未启用）")
def analyze():
    # Keep this endpoint fail-closed until access control and redaction exist.
    return JSONResponse(
        status_code=503,
        content={
            "request_id": str(uuid4()),
            "code": "AI_DISABLED",
            "message": "AI 告警分析尚未启用",
        },
    )
