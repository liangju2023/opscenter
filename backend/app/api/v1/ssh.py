import asyncio
import os
import time
from contextlib import suppress
from uuid import UUID, uuid4

import asyncssh
import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field

from app.api.dependencies import Admin, DB
from app.core.security import current_user, require_write_header
from app.db.connection import connect
from app.services.access import retire_asset_grants, terminal_for
from app.services.inventory import record_change
from app.services.ssh import check_target, connection, create_identity, failure, server_key

router = APIRouter(prefix="/assets/{asset_id}/ssh", tags=["SSH 管理"])


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version: int = Field(gt=0)
    revision: UUID | None = None
    username: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$")
    port: int = Field(ge=1, le=65535, strict=True)
    host_key: str = Field(max_length=2048)
    rotate: bool = Field(default=False, strict=True)


def read_profile(db, asset_id):
    return db.execute("""
        SELECT p.*, a.ip, a.lifecycle FROM ssh_profiles p
        JOIN assets a ON a.id=p.asset_id WHERE p.asset_id=%s
    """, (asset_id,)).fetchone()


def public_view(row):
    info = {k: row[k] for k in ("revision", "username", "port", "host_key", "public_key",
                                "verified_at", "last_result", "checked_at")}
    info["fingerprint"] = server_key(row["host_key"]).get_fingerprint()
    info["address_changed"] = row["ip"] != row["address"]
    return info


@router.get("")
def show(asset_id: int, db: DB, admin: Admin):
    row = read_profile(db, asset_id)
    return {"configured": bool(os.getenv("SSH_MASTER_KEY")), "profile": public_view(row) if row else None}


@router.put("", dependencies=[Depends(require_write_header)])
def save(asset_id: int, data: Settings, db: DB, admin: Admin):
    asset = db.execute("SELECT * FROM assets WHERE id=%s FOR UPDATE", (asset_id,)).fetchone()
    if not asset or asset["version"] != data.version:
        raise HTTPException(409, "资产已变化，请重新打开详情")
    check_target(asset)
    old = read_profile(db, asset_id)
    if (old["revision"] if old else None) != data.revision:
        raise HTTPException(409, "SSH 配置已变化，请重新打开详情")
    trusted = server_key(data.host_key).export_public_key().decode().strip()
    if not old or data.rotate:
        public, sealed = create_identity(asset_id)
    else:
        public, sealed = old["public_key"], old["sealed_key"]
    db.execute("""
        INSERT INTO ssh_profiles(asset_id,revision,address,username,port,host_key,public_key,sealed_key)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT(asset_id) DO UPDATE SET
            revision=excluded.revision, address=excluded.address, username=excluded.username,
            port=excluded.port, host_key=excluded.host_key, public_key=excluded.public_key,
            sealed_key=excluded.sealed_key, verified_at=NULL, checked_at=NULL,last_result=NULL
    """, (asset_id, uuid4(), asset["ip"], data.username, data.port, trusted, public, sealed))
    retire_asset_grants(db, asset_id, admin["id"], "SSH 配置变更，撤销授权")
    action = "轮换 SSH 密钥" if old and data.rotate else "保存 SSH 配置"
    record_change(db, asset_id, admin["id"], action)
    return public_view(read_profile(db, asset_id))


@router.delete("", dependencies=[Depends(require_write_header)])
def remove(asset_id: int, revision: UUID, db: DB, admin: Admin):
    if not db.execute("DELETE FROM ssh_profiles WHERE asset_id=%s AND revision=%s RETURNING asset_id",
                      (asset_id, revision)).fetchone():
        raise HTTPException(409, "SSH 配置已变化，请重新打开详情")
    retire_asset_grants(db, asset_id, admin["id"], "移除 SSH 配置，撤销授权")
    record_change(db, asset_id, admin["id"], "移除 SSH 配置")
    return {"ok": True}


def authorize(client, asset_id, revision, terminal=False, grant_id=None):
    # Do not retain transactions or role locks during network I/O.
    with connect() as db:
        user = current_user(db, client)
        if not user:
            raise HTTPException(401, "登录会话已失效")
        if user["role"] != "admin":
            if user["role"] != "operator" or not terminal or not grant_id:
                raise HTTPException(403, "无权访问此终端")
            grant = terminal_for(db, user["id"], asset_id)
            if not grant or grant["grant_id"] != grant_id or grant["revision"] != revision:
                raise HTTPException(403, "终端授权已失效")
        row = read_profile(db, asset_id)
        if not row or row["revision"] != revision or row["ip"] != row["address"]:
            raise HTTPException(409, "资产地址或 SSH 配置已变化，请重新打开详情")
        check_target(row)
        if terminal and not row["verified_at"]:
            raise HTTPException(409, "请先完成连接测试")
        return user["id"], row


def save_check(asset_id, revision, actor, error):
    with connect() as db:
        result = db.execute("""
            UPDATE ssh_profiles SET checked_at=now(), last_result=%s,
            verified_at=CASE WHEN %s THEN now() ELSE NULL END
            WHERE asset_id=%s AND revision=%s RETURNING checked_at,verified_at,last_result
        """, (error or "连接成功", error is None, asset_id, revision)).fetchone()
        if not result:
            raise HTTPException(409, "SSH 配置已变化，检查结果已丢弃")
        if error:
            retire_asset_grants(db, asset_id, actor, "SSH 验证失败，撤销授权")
        record_change(db, asset_id, actor, "SSH 测试失败" if error else "SSH 测试成功")
        return result


@router.post("/test", dependencies=[Depends(require_write_header)])
async def test_connection(asset_id: int, revision: UUID, request: Request):
    actor, profile = await asyncio.to_thread(authorize, request, asset_id, revision)
    error = None
    try:
        async with connection(profile):
            pass
    except (asyncssh.Error, OSError, HTTPException) as exc:
        error = failure(exc)
    return await asyncio.to_thread(save_check, asset_id, revision, actor, error)


def audit(asset_id, actor, action):
    with connect() as db:
        record_change(db, asset_id, actor, action)


def same_origin(ws: WebSocket):
    secure = ws.url.scheme == "wss" or os.getenv("COOKIE_SECURE") == "1"
    scheme = "https" if secure else "http"
    return ws.headers.get("origin") == f"{scheme}://{ws.headers['host']}"


async def relay(ws, process, asset_id, revision, grant_id):
    last_input = time.monotonic()

    async def input_stream():
        nonlocal last_input
        while True:
            message = await ws.receive_json()
            if not isinstance(message, dict):
                raise ValueError
            if message.get("type") == "resize":
                cols, rows = message.get("cols"), message.get("rows")
                if type(cols) is int and type(rows) is int and 1 <= cols <= 500 and 1 <= rows <= 200:
                    process.change_terminal_size(cols, rows)
                    continue
            text = message.get("data")
            if message.get("type") != "input" or not isinstance(text, str) or len(text) > 16384:
                raise ValueError
            last_input = time.monotonic()
            process.stdin.write(text)
            await process.stdin.drain()

    async def output_stream():
        while chunk := await process.stdout.read(8192):
            await ws.send_json({"type": "output", "data": chunk})

    async def monitor():
        while True:
            await asyncio.sleep(5)
            if time.monotonic() - last_input >= 900:
                raise HTTPException(408, "终端闲置 15 分钟，已断开")
            await asyncio.to_thread(authorize, ws, asset_id, revision, True, grant_id)

    tasks = [asyncio.create_task(fn()) for fn in (input_stream, output_stream, monitor)]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@router.websocket("/terminal")
async def terminal(ws: WebSocket, asset_id: int, revision: UUID, grant_id: int | None = None):
    if not same_origin(ws):
        await ws.close(code=1008)
        return
    try:
        actor, profile = await asyncio.to_thread(authorize, ws, asset_id, revision, True, grant_id)
    except (HTTPException, psycopg.Error):
        await ws.close(code=1008)
        return
    await ws.accept()
    reason = "终端已关闭"
    opened = False
    try:
        async with connection(profile) as client:
            await asyncio.to_thread(authorize, ws, asset_id, revision, True, grant_id)
            async with asyncio.timeout(10):
                process = await client.create_process(term_type="xterm-256color", term_size=(100, 28),
                                                      stderr=asyncssh.STDOUT, errors="replace")
            await asyncio.to_thread(authorize, ws, asset_id, revision, True, grant_id)
            await asyncio.to_thread(audit, asset_id, actor, "打开 SSH 终端")
            opened = True
            await ws.send_json({"type": "ready"})
            await relay(ws, process, asset_id, revision, grant_id)
    except WebSocketDisconnect:
        return
    except (asyncssh.Error, OSError, HTTPException) as exc:
        reason = failure(exc)
    except (ValueError, KeyError, psycopg.Error):
        reason = "会话检查或终端消息异常，连接已关闭"
    finally:
        with suppress(WebSocketDisconnect, RuntimeError, OSError):
            await ws.close(code=1000 if opened else 1011, reason=reason)
        await asyncio.to_thread(audit, asset_id, actor, "关闭 SSH 终端" if opened else "SSH 终端连接失败")
