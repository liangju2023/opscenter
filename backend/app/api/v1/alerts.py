from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.dependencies import Admin, DB, User
from app.ai.adapter import settings
from app.services.inspection import CHECKS, alert_facts
from app.core.security import require_write_header
from app.services.alerts import current_rules, event

router = APIRouter(prefix="/alerts", tags=["告警中心"], dependencies=[Depends(require_write_header)])
Percent = Annotated[int, Field(ge=1, le=100)]
State = Literal["all", "pending", "claimed", "recovered", "closed"]


class Rules(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    version: int = Field(gt=0)
    cpu: Percent
    memory: Percent
    disk: Percent
    consecutive: int = Field(ge=1, le=10)
    timeout: int = Field(ge=35, le=3600)


class Action(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    action: Literal["claim", "note", "close"]
    note: str = Field(default="", max_length=500)
    version: int = Field(gt=0)


@router.get("/summary")
def summary(db: DB, user: User):
    return db.execute("""
        SELECT count(*) FILTER (WHERE recovered_at IS NULL) AS active,
               count(*) FILTER (WHERE recovered_at IS NOT NULL) AS recovered,
               count(*) FILTER (WHERE recovered_at IS NULL AND owner_id IS NULL) AS pending
        FROM alerts WHERE closed_at IS NULL
    """).fetchone()


@router.get("")
def listing(db: DB, user: User, state: State = "all", q: str = Query("", max_length=96),
            page: int = Query(1, ge=1, le=1000000)):
    if "\x00" in q:
        raise HTTPException(400, "请检查搜索内容")
    search = " WHERE strpos(lower(concat_ws(' ',name,ip,environment,owner)), lower(%s))>0"
    params = [q.strip()]
    rows = db.execute("SELECT state,count(*) AS n FROM alert_overview" + search + " GROUP BY state",
                      params).fetchall()
    counts = {r["state"]: r["n"] for r in rows}
    counts["all"] = sum(counts.values())
    if state != "all":
        search += " AND state=%s"
        params.append(state)
    size = 12
    pages = max(1, (counts.get(state, 0)+size-1)//size)
    page = min(page, pages)
    items = db.execute("SELECT * FROM alert_overview" + search + """
        ORDER BY (closed_at IS NOT NULL), (recovered_at IS NOT NULL), (owner_id IS NOT NULL), id DESC
        LIMIT %s OFFSET %s
    """, [*params, size, (page-1)*size]).fetchall()
    coverage = db.execute("""
        SELECT count(*) AS total FROM assets a JOIN metric_sources s ON s.asset_id=a.id
        WHERE a.lifecycle='使用中'
    """).fetchone()
    return {"items": items, "counts": counts, "page": page, "pages": pages,
            "monitored": coverage["total"], "rules": current_rules(db)}


@router.put("/rules")
def save_rules(data: Rules, db: DB, admin: Admin):
    # Admin writes are serialized by require_admin.
    rules = current_rules(db)
    if rules["version"] != data.version:
        raise HTTPException(409, "规则已更新，请重新打开设置")
    config = data.model_dump(exclude={"version"})
    if any(rules[k] != v for k, v in config.items()):
        db.execute("""
            INSERT INTO alert_rules(cpu,memory,disk,consecutive,timeout,changed_by)
            VALUES (%(cpu)s,%(memory)s,%(disk)s,%(consecutive)s,%(timeout)s,%(actor)s)
        """, {**config, "actor": admin["id"]})
    return current_rules(db)


def read_detail(db, alert_id):
    row = db.execute("SELECT * FROM alert_overview WHERE id=%s", (alert_id,)).fetchone()
    if not row:
        raise HTTPException(404, "告警不存在")
    row["facts"] = alert_facts(db, row)
    row["check"] = CHECKS[row["metric"]]
    row["analysis_enabled"] = settings() is not None
    row["events"] = db.execute("""
        SELECT e.id,e.created_at,e.action,e.note,u.username AS actor
        FROM alert_events e LEFT JOIN accounts u ON u.id=e.actor_id
        WHERE e.alert_id=%s ORDER BY e.id DESC
    """, (alert_id,)).fetchall()
    return row


@router.get("/{alert_id}")
def detail(alert_id: int, db: DB, user: User):
    return read_detail(db, alert_id)


@router.post("/{alert_id}/actions")
def handle(alert_id: int, data: Action, db: DB, admin: Admin):
    row = db.execute("SELECT * FROM alerts WHERE id=%s FOR UPDATE", (alert_id,)).fetchone()
    if not row:
        raise HTTPException(404, "告警不存在")
    if row["closed_at"] or row["version"] != data.version:
        raise HTTPException(409, "告警状态已变化，请刷新详情后重试")
    if "\x00" in data.note or (data.action != "claim" and not data.note):
        raise HTTPException(422, "请填写处理记录或关闭说明")
    if data.action == "claim":
        if row["recovered_at"] or row["owner_id"] == admin["id"]:
            raise HTTPException(409, "当前告警无需认领")
        label = "接手处理" if row["owner_id"] else "认领告警"
        db.execute("UPDATE alerts SET owner_id=%s WHERE id=%s", (admin["id"], alert_id))
    elif data.action == "close":
        if not row["recovered_at"]:
            raise HTTPException(409, "异常尚未恢复，暂时无法关闭")
        label = "确认关闭"
        db.execute("UPDATE alerts SET closed_at=now() WHERE id=%s", (alert_id,))
    else:
        label = "处理记录"
    db.execute("UPDATE alerts SET version=version+1 WHERE id=%s", (alert_id,))
    event(db, alert_id, label, data.note, admin["id"])
    return read_detail(db, alert_id)
