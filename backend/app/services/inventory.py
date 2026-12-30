import csv
from io import StringIO

from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas.assets import Asset

COLUMNS = {
    "name": "资产名称", "ip": "IP 地址", "environment": "环境", "group_name": "分组",
    "service": "所属服务", "owner": "负责人", "os": "操作系统", "lifecycle": "状态", "notes": "备注",
}


def parse_csv(content: str):
    """Parse a complete file before any group or asset is created."""
    if len(content.encode("utf-8")) > 512 * 1024:
        raise HTTPException(413, "文件不能超过 512 KB")
    reader = csv.reader(StringIO(content.lstrip("\ufeff"), newline=""), strict=True)
    rows, errors = [], []
    seen = {}
    try:
        header = [h.strip() for h in next(reader, [])]
        if sorted(header) != sorted(COLUMNS.values()):
            raise HTTPException(400, "表头与模板不符，请保留模板的全部列，勿添加密码等其他字段")
        for record in reader:
            if not any(value.strip() for value in record):
                continue
            if len(rows) + len(errors) >= 500:
                raise HTTPException(400, "每次最多导入 500 条资产")
            line = reader.line_num
            if len(record) != len(header):
                errors.append(f"第 {line} 行：列数与表头不一致")
                continue
            raw = dict(zip(header, record))
            values = {field: raw[label].strip() for field, label in COLUMNS.items()
                      if raw[label].strip()}
            try:
                asset = Asset.model_validate(values)
            except ValidationError as exc:
                names = "、".join(COLUMNS[e["loc"][0]] for e in exc.errors())
                errors.append(f"第 {line} 行：请检查{names}")
                continue
            key = (asset.environment, asset.name.lower())
            if key in seen:
                errors.append(f"第 {line} 行：与第 {seen[key]} 行在同一环境重名")
            else:
                seen[key] = line
                rows.append((line, asset))
    except csv.Error:
        raise HTTPException(400, f"第 {reader.line_num} 行附近的 CSV 格式有误") from None
    if not rows and not errors:
        raise HTTPException(400, "没有可导入的数据")
    return rows, errors


def record_change(db, asset_id, actor_id, action):
    db.execute("INSERT INTO asset_events (asset_id,actor_id,action) VALUES (%s,%s,%s)",
               (asset_id, actor_id, action))


def add_asset(db, asset: Asset, actor_id: int, action="新增资产"):
    db.execute("INSERT INTO asset_groups VALUES (%s) ON CONFLICT DO NOTHING", (asset.group_name,))
    row = db.execute("""
        INSERT INTO assets (name,ip,environment,group_name,service,owner,os,lifecycle,notes)
        VALUES (%(name)s,%(ip)s,%(environment)s,%(group_name)s,%(service)s,%(owner)s,
                %(os)s,%(lifecycle)s,%(notes)s)
        ON CONFLICT DO NOTHING RETURNING id
    """, asset.model_dump()).fetchone()
    if not row:
        raise HTTPException(409, "该环境已有同名资产，请调整名称后重试")
    record_change(db, row["id"], actor_id, action)
    return row
