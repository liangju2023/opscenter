"""Generate a local, expiring setup code. No password is set by this command."""
import secrets

from app.core.security import digest
from app.db.connection import connect


def issue_code():
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(6282048)")
        if db.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
            raise SystemExit("已有管理员，初始化已关闭。")
        code = secrets.token_urlsafe(18)
        db.execute("""
            INSERT INTO setup_code (digest,expires_at)
            VALUES (%s,now()+interval '10 minutes')
            ON CONFLICT (singleton) DO UPDATE
            SET digest=excluded.digest, expires_at=excluded.expires_at
        """, (digest(code),))
    return code


if __name__ == "__main__":
    print("一次性初始化码（10 分钟有效）")
    print(issue_code())
