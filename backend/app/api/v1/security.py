from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.dependencies import Admin, DB
from app.core.security import require_write_header
from app.schemas.assets import Environment, GroupName
from app.services.access import terminal_for

router = APIRouter(prefix="/security", tags=["安全中心"], dependencies=[Depends(require_write_header)])
Category = Literal["all", "login", "account", "ssh", "grant", "asset", "alert", "release", "analysis"]


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    account_id: int = Field(gt=0, strict=True)
    asset_id: int = Field(gt=0, strict=True)
    environment: Environment
    group_name: GroupName
    version: int = Field(gt=0, strict=True)
    revision: UUID
    minutes: Literal[15, 60, 240, 480]
    reason: str = Field(min_length=1, max_length=200)


@router.get("/summary")
def summary(db: DB, admin: Admin):
    totals = db.execute("""
        SELECT (SELECT count(*) FROM sessions WHERE expires_at>now()) AS sessions,
               (SELECT count(*) FROM accounts WHERE enabled AND role='admin') AS admins,
               (SELECT count(*) FROM active_grants) AS grants,
               (SELECT count(*) FROM auth_events WHERE action='登录失败'
                AND created_at>=now()-interval '24 hours') AS failures,
               (SELECT count(*) FROM active_grants WHERE expires_at<=now()+interval '15 minutes') AS expiring
    """).fetchone()
    totals["warnings"] = db.execute("""
        SELECT coalesce(a.username,'未识别账号') AS target,count(*) AS failures,max(e.created_at) AS latest
        FROM auth_events e LEFT JOIN accounts a ON a.id=e.account_id
        WHERE e.created_at>=now()-interval '15 minutes' AND e.action='登录失败'
        GROUP BY e.account_id,a.username HAVING count(*)>=3
        ORDER BY latest DESC LIMIT 10
    """).fetchall()
    return totals


@router.get("/events")
def events(db: DB, admin: Admin, category: Category = "all", q: str = Query("", max_length=96),
           days: int = Query(7, ge=1, le=365), page: int = Query(1, ge=1, le=1000000)):
    if "\x00" in q:
        raise HTTPException(400, "请检查搜索内容")
    where = " WHERE created_at >= now() - %s * interval '1 day'"
    params = [days]
    if category != "all":
        where += " AND category=%s"
        params.append(category)
    if q.strip():
        where += " AND strpos(lower(concat_ws(' ',actor,action,target)),lower(%s))>0"
        params.append(q.strip())
    total = db.execute("SELECT count(*) AS n FROM security_events" + where, params).fetchone()["n"]
    size = 15
    pages = max(1, (total + size - 1) // size)
    page = min(page, pages)
    items = db.execute("""
        SELECT e.*,g.reason,g.environment,g.group_name,g.login_name,g.expires_at
        FROM (SELECT * FROM security_events
    """ + where + """
              ORDER BY created_at DESC,id DESC LIMIT %s OFFSET %s) e
        LEFT JOIN terminal_grants g ON g.id=e.grant_id
        ORDER BY e.created_at DESC,e.id DESC
    """, [*params, size, (page-1)*size]).fetchall()
    return {"items": items, "total": total, "page": page, "pages": pages}


@router.get("/grants")
def grants(db: DB, admin: Admin):
    operators = db.execute("SELECT id,username FROM accounts WHERE role='operator' AND enabled ORDER BY username").fetchall()
    assets = db.execute("SELECT * FROM available_terminals ORDER BY environment,group_name,name").fetchall()
    items = db.execute("""
        SELECT g.id,g.name,g.environment,g.group_name,g.login_name,g.asset_id,g.created_at,
               g.expires_at,g.reason,a.username,u.username AS issuer,
               g.expires_at<=now()+interval '15 minutes' AS expiring
        FROM terminal_grants g JOIN active_grants t ON g.id=t.id
        JOIN accounts a ON a.id=g.account_id JOIN accounts u ON u.id=g.granted_by
        ORDER BY g.expires_at
    """).fetchall()
    return {"operators": operators, "assets": assets, "items": items}


@router.post("/grants", status_code=201)
def grant(data: Grant, db: DB, admin: Admin):
    if "\x00" in data.reason:
        raise HTTPException(422, "请检查授权说明")
    if not db.execute("SELECT 1 FROM accounts WHERE id=%s AND enabled AND role='operator'",
                      (data.account_id,)).fetchone():
        raise HTTPException(409, "只能授权给已启用的运维员")
    # Admin writes hold the shared project advisory lock. Also serialize with SSH test results.
    asset = db.execute("""
        SELECT * FROM available_terminals WHERE asset_id=%s AND environment=%s AND group_name=%s
        AND version=%s AND revision=%s FOR SHARE
    """, (data.asset_id, data.environment, data.group_name, data.version, data.revision)).fetchone()
    if not asset:
        raise HTTPException(409, "资产或 SSH 验证已变化，请刷新后再授权")
    if terminal_for(db, data.account_id, data.asset_id):
        raise HTTPException(409, "该运维员已有此主机的有效授权")
    return db.execute("""
        INSERT INTO terminal_grants(account_id,asset_id,revision,environment,group_name,name,login_name,
                                    granted_by,reason,expires_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,now()+%s * interval '1 minute')
        RETURNING id,expires_at
    """, (data.account_id, data.asset_id, data.revision, data.environment, data.group_name,
          asset["name"], asset["login_name"], admin["id"], data.reason, data.minutes)).fetchone()


@router.delete("/grants/{grant_id}")
def revoke(grant_id: int, db: DB, admin: Admin):
    if not db.execute("""
        UPDATE terminal_grants SET revoked_at=now(),revoked_by=%s,end_reason='手动撤销终端授权'
        WHERE id=%s AND revoked_at IS NULL AND expires_at>now() RETURNING id
    """, (admin["id"], grant_id)).fetchone():
        raise HTTPException(409, "该授权已撤销或到期")
    return {"ok": True}
