from typing import Annotated

from fastapi import Depends, HTTPException, Request
from psycopg import Connection

from app.core.security import current_user
from app.db.connection import transaction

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
