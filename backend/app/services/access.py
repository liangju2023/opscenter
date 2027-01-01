"""Evaluate and retire explicit terminal access independently of the browser."""


def terminal_for(db, account_id, asset_id):
    return db.execute("""
        SELECT id AS grant_id,revision,login_name,port,expires_at FROM active_grants
        WHERE account_id=%s AND asset_id=%s
    """, (account_id, asset_id)).fetchone()


def retire_asset_grants(db, asset_id, actor, reason):
    db.execute("""
        UPDATE terminal_grants SET revoked_at=now(),revoked_by=%s,end_reason=%s
        WHERE asset_id=%s AND revoked_at IS NULL AND expires_at>now()
    """, (actor, reason, asset_id))


def retire_account_grants(db, account_id, actor):
    db.execute("""
        UPDATE terminal_grants SET revoked_at=now(),revoked_by=%s,end_reason='成员权限变更，撤销授权'
        WHERE account_id=%s AND revoked_at IS NULL AND expires_at>now()
    """, (actor, account_id))
