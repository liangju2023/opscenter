import hashlib
import os
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException, Request, Response

hasher = PasswordHasher()
DUMMY_HASH = hasher.hash(secrets.token_urlsafe())
COOKIE = "opscenter_session"
TTL = 12 * 3600


def digest(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def matches(encoded: str, password: str) -> bool:
    try:
        return hasher.verify(encoded, password)
    except VerifyMismatchError:
        return False


def current_user(db, request: Request):
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    return db.execute("""
        SELECT a.id, a.username, a.role FROM sessions s
        JOIN accounts a ON s.account_id=a.id
        WHERE s.digest=%s AND s.expires_at>now() AND a.enabled
    """, (digest(token),)).fetchone()


def revoke(db, request: Request):
    db.execute("DELETE FROM sessions WHERE digest=%s OR expires_at<=now()",
               (digest(request.cookies.get(COOKIE, "")),))


def sign_in(db, request: Request, response: Response, user: dict):
    revoke(db, request)
    db.execute("INSERT INTO auth_events(account_id,action) VALUES (%s,'登录成功')", (user["id"],))
    token = secrets.token_urlsafe(32)
    db.execute("UPDATE accounts SET last_login=now() WHERE id=%s", (user["id"],))
    db.execute("""
        INSERT INTO sessions (digest,account_id,expires_at)
        VALUES (%s,%s,now()+%s*interval '1 second')
    """, (digest(token), user["id"], TTL))
    response.set_cookie(COOKIE, token, max_age=TTL, path="/api", httponly=True,
                        secure=os.getenv("COOKIE_SECURE") == "1", samesite="strict")
    return {key: user[key] for key in ("id", "username", "role")}


def require_write_header(request: Request):
    if request.method not in ("GET", "HEAD") and request.headers.get("X-OpsCenter") != "1":
        raise HTTPException(403, "请从运维中心页面提交请求")
