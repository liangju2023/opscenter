from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg import Connection

from app.core.security import (
    COOKIE, DUMMY_HASH, current_user, digest, hasher, matches, require_write_header,
    revoke, sign_in,
)
from app.db.connection import transaction
from app.schemas.accounts import Credentials, Setup, ChangePassword, ChangeAccess, NewAccount

router = APIRouter(tags=["账号与权限"], dependencies=[Depends(require_write_header)])
DB = Annotated[Connection, Depends(transaction, scope="function")]


def require_user(request: Request, db: DB):
    user = current_user(db, request)
    if not user:
        raise HTTPException(401, "请重新登录")
    return user


def require_admin(db: DB, request: Request):
    # Serialize role changes before checking the actor, including concurrent admins.
    if request.method != "GET":
        db.execute("SELECT pg_advisory_xact_lock(6282049)")
    user = require_user(request, db)
    if user["role"] != "admin":
        raise HTTPException(403, "仅管理员可以执行此操作")
    return user


Admin = Annotated[dict, Depends(require_admin)]
User = Annotated[dict, Depends(require_user)]


def audit(db, actor: int, target: int, action: str):
    db.execute("INSERT INTO account_events(actor_id,target_id,action) VALUES (%s,%s,%s)",
               (actor, target, action))


def create(db, data: Credentials, role: str):
    user = db.execute("""
        INSERT INTO accounts(username,password_hash,role) VALUES (%s,%s,%s)
        ON CONFLICT (username) DO NOTHING RETURNING id,username,role
    """, (data.username, hasher.hash(data.password.get_secret_value()), role)).fetchone()
    if not user:
        raise HTTPException(409, "用户名已存在")
    return user


@router.get("/auth/session")
def session(db: DB, request: Request):
    user = current_user(db, request)
    return {"user": user, "setup": not user and not db.execute(
        "SELECT 1 FROM accounts LIMIT 1").fetchone()}


@router.post("/auth/setup")
def setup(data: Setup, db: DB, request: Request, response: Response):
    db.execute("SELECT pg_advisory_xact_lock(6282048)")
    if db.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
        raise HTTPException(409, "初始化已完成，请登录")
    if not db.execute(
        "DELETE FROM setup_code WHERE digest=%s AND expires_at>now() RETURNING singleton",
        (digest(data.code.get_secret_value()),),
    ).fetchone():
        raise HTTPException(400, "初始化码错误或已过期，请在终端重新生成")
    user = create(db, data, "admin")
    audit(db, user["id"], user["id"], "初始化管理员")
    return sign_in(db, request, response, user)


@router.post("/auth/login")
def login(data: Credentials, db: DB, request: Request, response: Response):
    user = db.execute("SELECT * FROM accounts WHERE username=%s FOR UPDATE",
                      (data.username,)).fetchone()
    valid = matches(user["password_hash"] if user else DUMMY_HASH, data.password.get_secret_value())
    if not user or not valid or not user["enabled"]:
        raise HTTPException(401, "用户名或密码错误，或账号已停用")
    return sign_in(db, request, response, user)


@router.post("/auth/logout")
def logout(db: DB, request: Request, response: Response):
    revoke(db, request)
    response.delete_cookie(COOKIE, path="/api")
    return {"ok": True}


@router.post("/auth/password")
def change_password(data: ChangePassword, db: DB, user: User, response: Response):
    row = db.execute("SELECT password_hash FROM accounts WHERE id=%s FOR UPDATE",
                     (user["id"],)).fetchone()
    if not matches(row["password_hash"], data.current_password.get_secret_value()):
        raise HTTPException(400, "当前密码不正确")
    if data.password == data.current_password:
        raise HTTPException(400, "新密码不能与原密码相同")
    db.execute("UPDATE accounts SET password_hash=%s WHERE id=%s",
               (hasher.hash(data.password.get_secret_value()), user["id"]))
    db.execute("DELETE FROM sessions WHERE account_id=%s", (user["id"],))
    audit(db, user["id"], user["id"], "修改密码")
    response.delete_cookie(COOKIE, path="/api")
    return {"ok": True}


@router.get("/accounts")
def list_accounts(db: DB, admin: Admin):
    return db.execute("""
        SELECT id,username,role,enabled,created_at,last_login FROM accounts ORDER BY id
    """).fetchall()


@router.post("/accounts", status_code=201)
def add_account(data: NewAccount, db: DB, admin: Admin):
    user = create(db, data, data.role)
    audit(db, admin["id"], user["id"], "创建管理员" if data.role == "admin" else "创建查看者")
    return user


@router.patch("/accounts/{account_id}")
def update_access(account_id: int, data: ChangeAccess, db: DB, admin: Admin):
    if account_id == admin["id"]:
        raise HTTPException(409, "不能停用自己或更改自己的角色")
    target = db.execute("""
        UPDATE accounts SET role=%s, enabled=%s WHERE id=%s RETURNING id,username,role,enabled
    """, (data.role, data.enabled, account_id)).fetchone()
    if not target:
        raise HTTPException(404, "账号不存在")
    db.execute("DELETE FROM sessions WHERE account_id=%s", (account_id,))
    action = "启用" if data.enabled else "停用"
    audit(db, admin["id"], account_id, action + ("管理员" if data.role == "admin" else "查看者"))
    return target


@router.get("/account-events")
def account_events(db: DB, admin: Admin):
    return db.execute("""
        SELECT e.id, e.created_at, a.username AS actor, t.username AS target, e.action
        FROM account_events e JOIN accounts a ON a.id=e.actor_id
        JOIN accounts t ON t.id=e.target_id ORDER BY e.id DESC LIMIT 50
    """).fetchall()
