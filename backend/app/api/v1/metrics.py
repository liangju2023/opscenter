from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.dependencies import DB, User
from app.core.security import digest
from app.services.alerts import evaluate
from app.services.inspection import inspect_host

router = APIRouter(tags=["主机监控"])
Reporter = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]
Capacity = Annotated[int, Field(ge=0, le=2**63 - 1)]


class Sample(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)
    cpu: float = Field(ge=0, le=100)
    cores: int = Field(ge=1, le=65536)
    memory_total: Capacity
    memory_available: Capacity
    disk_total: Capacity
    disk_free: Capacity
    interface: str = Field(pattern=r"^[a-zA-Z0-9_.:-]{1,64}$")
    rx: Capacity | None
    tx: Capacity | None

    @model_validator(mode="after")
    def valid_counters(self):
        if (not self.memory_total or self.memory_available > self.memory_total
                or not self.disk_total or self.disk_free > self.disk_total
                or (self.rx is None) != (self.tx is None)):
            raise ValueError("无效的主机指标")
        return self


@router.post("/assets/{asset_id}/metrics", status_code=201)
def report(asset_id: int, data: Sample, db: DB, auth: Reporter):
    if not auth:
        raise HTTPException(401, "缺少采集凭据")
    # Lock the inventory row before its credential, in the same order as an asset edit.
    source = db.execute("""
        SELECT a.lifecycle FROM assets a JOIN metric_sources s ON s.asset_id=a.id
        WHERE a.id=%s AND s.token_digest=%s FOR SHARE OF a
    """, (asset_id, digest(auth.credentials))).fetchone()
    if not source or source["lifecycle"] == "已下线":
        raise HTTPException(403, "采集凭据无效或资产不可用")
    accepted = db.execute("""
        UPDATE metric_sources SET last_seen=now() WHERE asset_id=%s AND token_digest=%s
        AND (last_seen IS NULL OR last_seen <= now() - interval '5 seconds') RETURNING asset_id
    """, (asset_id, digest(auth.credentials))).fetchone()
    if not accepted:
        raise HTTPException(429, "请降低采集频率")
    db.execute("""
        INSERT INTO host_metrics(asset_id,cpu,cores,memory_total,memory_available,
            disk_total,disk_free,interface,rx,tx)
        VALUES (%(id)s,%(cpu)s,%(cores)s,%(memory_total)s,%(memory_available)s,
            %(disk_total)s,%(disk_free)s,%(interface)s,%(rx)s,%(tx)s)
    """, {**data.model_dump(), "id": asset_id})
    db.execute("DELETE FROM host_metrics WHERE asset_id=%s AND sampled_at < now()-interval '1 hour'",
               (asset_id,))
    if source["lifecycle"] == "使用中":
        evaluate(db, asset_id)
    return {"ok": True}


@router.get("/hosts")
def dashboard(db: DB, user: User, asset_id: int | None = Query(None, gt=0)):
    hosts = db.execute("""
        SELECT a.id, a.name, a.environment, host(a.ip) AS ip, a.os, a.lifecycle,
               s.asset_id IS NOT NULL AS paired, s.last_seen,
               COALESCE(s.last_seen >= now()-interval '35 seconds', false) AS fresh
        FROM assets a LEFT JOIN metric_sources s ON s.asset_id=a.id
        ORDER BY (a.lifecycle='已下线'), (s.asset_id IS NULL), a.id
    """).fetchall()
    if not hosts and asset_id is None:
        return {"hosts": [], "samples": []}
    if asset_id is None:
        asset_id = hosts[0]["id"]
    elif not any(host["id"] == asset_id for host in hosts):
        raise HTTPException(404, "未找到资产")
    samples = db.execute("""
        SELECT m.sampled_at,m.cpu,m.cores,m.memory_total,m.memory_available,
               m.disk_total,m.disk_free,m.interface,m.rx,m.tx
        FROM host_metrics m JOIN metric_sources s ON s.asset_id=m.asset_id
        WHERE m.asset_id=%s AND m.sampled_at >= greatest(s.enrolled_at,now()-interval '1 hour')
        ORDER BY m.sampled_at
    """, (asset_id,)).fetchall()
    return {"hosts": hosts, "samples": samples, "now": db.execute("SELECT now() AS ts").fetchone()["ts"]}


@router.get("/hosts/{asset_id}/inspection", summary="主机最近一小时巡检")
def inspection(asset_id: int, db: DB, user: User):
    return inspect_host(db, asset_id)
