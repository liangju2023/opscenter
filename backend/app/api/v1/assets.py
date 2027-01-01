from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg.errors import UniqueViolation

from app.api.dependencies import Admin, DB, User
from app.core.security import require_write_header
from app.services.alerts import retire
from app.services.access import retire_asset_grants, terminal_for
from app.schemas.assets import Asset, EditAsset, Environment, Group, ImportFile, Lifecycle
from app.services.inventory import COLUMNS, add_asset, parse_csv, record_change

router = APIRouter(prefix="/assets", tags=["资产中心"], dependencies=[Depends(require_write_header)])


@router.get("")
def inventory(db: DB, user: User, q: str = Query("", max_length=96),
              group: str = Query("", max_length=48), environment: Environment | None = None,
              lifecycle: Lifecycle | None = None, page: int = Query(1, ge=1, le=1000000)):
    if "\x00" in q or "\x00" in group:
        raise HTTPException(400, "筛选条件包含无效字符")
    groups = db.execute("""
        SELECT g.name, count(a.id) AS count FROM asset_groups g
        LEFT JOIN assets a ON a.group_name=g.name
        GROUP BY g.name ORDER BY (g.name='未分组') DESC, g.name
    """).fetchall()
    filters, params = [], []
    for field, value in (("group_name", group), ("environment", environment), ("lifecycle", lifecycle)):
        if value:
            filters.append(field + "=%s")
            params.append(value)
    if q.strip():
        filters.append("strpos(lower(concat_ws(' ',name,host(ip),service,owner,os)),lower(%s))>0")
        params.append(q.strip())
    where = " WHERE " + " AND ".join(filters) if filters else ""
    total = db.execute("SELECT count(*) AS n FROM assets" + where, params).fetchone()["n"]
    size = 15
    page = min(page, max(1, (total + size - 1) // size))
    items = db.execute("""
        SELECT id,name,host(ip) AS ip,environment,group_name,lifecycle,service,owner,os
        FROM assets
    """ + where + " ORDER BY updated_at DESC, id DESC LIMIT %s OFFSET %s",
                       [*params, size, (page-1)*size]).fetchall()
    return {"groups": groups, "items": items, "total": total, "page": page, "size": size}


@router.post("/groups", status_code=201)
def create_group(data: Group, db: DB, admin: Admin):
    row = db.execute("INSERT INTO asset_groups VALUES (%s) ON CONFLICT DO NOTHING RETURNING name",
                     (data.group_name,)).fetchone()
    if not row:
        raise HTTPException(409, "分组已存在")
    return row


@router.post("", status_code=201)
def create_asset(data: Asset, db: DB, admin: Admin):
    return add_asset(db, data, admin["id"])


@router.post("/import")
def import_assets(data: ImportFile, db: DB, admin: Admin):
    rows, errors = parse_csv(data.content)
    taken = db.execute("""
        SELECT environment, lower(name) AS key FROM assets
        WHERE lower(name)=ANY(%s)
    """, ([asset.name.lower() for _, asset in rows],)).fetchall()
    existing = {(row["environment"], row["key"]) for row in taken}
    for line, asset in rows:
        if (asset.environment, asset.name.lower()) in existing:
            errors.append(f"第 {line} 行：该环境已有同名资产")
    if errors:
        return {"errors": errors, "count": 0, "preview": [], "imported": False}
    if data.confirm:
        for _, asset in rows:
            add_asset(db, asset, admin["id"], "批量导入")
    return {"errors": [], "count": len(rows), "preview": [asset for _, asset in rows[:5]],
            "imported": data.confirm}


@router.get("/{asset_id}")
def detail(asset_id: int, db: DB, user: User):
    row = db.execute("SELECT *,host(ip) AS address FROM assets WHERE id=%s",
                     (asset_id,)).fetchone()
    if not row:
        raise HTTPException(404, "未找到资产")
    row["ip"] = row.pop("address")
    if user["role"] == "operator":
        row["terminal"] = terminal_for(db, user["id"], asset_id)
    row["events"] = db.execute("""
        SELECT e.id, e.action, e.created_at, a.username AS actor FROM asset_events e
        JOIN accounts a ON a.id=e.actor_id
        WHERE e.asset_id=%s ORDER BY e.id DESC LIMIT 20
    """, (asset_id,)).fetchall()
    return row


@router.put("/{asset_id}")
def update_asset(asset_id: int, data: EditAsset, db: DB, admin: Admin):
    old = db.execute("SELECT * FROM assets WHERE id=%s FOR UPDATE", (asset_id,)).fetchone()
    if not old:
        raise HTTPException(404, "未找到资产")
    if old["version"] != data.version:
        raise HTTPException(409, "资产已变更，请关闭窗口并重新打开详情后编辑")
    fields = [label for key, label in COLUMNS.items() if str(old[key]) != getattr(data, key)]
    if not fields:
        return {"id": asset_id}
    db.execute("INSERT INTO asset_groups VALUES (%s) ON CONFLICT DO NOTHING", (data.group_name,))
    try:
        db.execute("""
            UPDATE assets SET name=%(name)s, ip=%(ip)s, environment=%(environment)s,
                group_name=%(group_name)s, service=%(service)s, owner=%(owner)s, os=%(os)s,
                lifecycle=%(lifecycle)s, notes=%(notes)s, updated_at=now(), version=version+1
            WHERE id=%(id)s
        """, {**data.model_dump(), "id": asset_id})
    except UniqueViolation:
        raise HTTPException(409, "该环境已有同名资产") from None
    if (old["group_name"] != data.group_name or old["environment"] != data.environment
            or str(old["ip"]) != data.ip or data.lifecycle != "使用中"):
        retire_asset_grants(db, asset_id, admin["id"], "资产变更，撤销授权")
    if str(old["ip"]) != data.ip or old["environment"] != data.environment or data.lifecycle == "已下线":
        # Invalidate open sessions and in-flight tests even if the change is later reversed.
        db.execute("""
            UPDATE ssh_profiles SET revision=gen_random_uuid(), verified_at=NULL,
                checked_at=NULL, last_result=NULL WHERE asset_id=%s
        """, (asset_id,))
        revoked = db.execute("DELETE FROM metric_sources WHERE asset_id=%s RETURNING asset_id",
                             (asset_id,)).fetchone()
        if revoked:
            record_change(db, asset_id, admin["id"], "撤销主机采集授权")
        retire(db, asset_id, "地址、环境变更或资产下线", admin["id"])
    elif old["lifecycle"] != data.lifecycle and data.lifecycle == "维护中":
        retire(db, asset_id, "资产进入维护状态", admin["id"])
    record_change(db, asset_id, admin["id"], "修改" + "、".join(fields))
    return {"id": asset_id}
