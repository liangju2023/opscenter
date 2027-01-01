"""Authentication history and temporary access to verified terminals."""
from alembic import op

revision = "0006_security"
down_revision = "0005_alerts"


def upgrade():
    op.execute("ALTER TABLE accounts DROP CONSTRAINT accounts_role_check")
    op.execute("""ALTER TABLE accounts ADD CONSTRAINT accounts_role_check
                  CHECK (role IN ('admin','viewer','operator'))""")
    op.execute("""
        CREATE TABLE auth_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            account_id bigint REFERENCES accounts(id),
            action text NOT NULL CHECK (action IN ('登录成功','登录失败','退出登录')),
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX auth_events_by_time ON auth_events(created_at DESC)")
    op.execute("""
        CREATE TABLE terminal_grants (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            account_id bigint NOT NULL REFERENCES accounts(id),
            asset_id bigint NOT NULL REFERENCES assets(id),
            revision uuid NOT NULL,
            environment text NOT NULL,
            group_name text NOT NULL,
            name text NOT NULL,
            login_name text NOT NULL,
            granted_by bigint NOT NULL REFERENCES accounts(id),
            reason varchar(200) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL CHECK (expires_at > created_at),
            revoked_at timestamptz,
            revoked_by bigint REFERENCES accounts(id),
            end_reason text
        )
    """)
    op.execute("""CREATE INDEX grant_lookup ON terminal_grants(account_id,asset_id,expires_at)
                  WHERE revoked_at IS NULL""")
    op.execute("""
        CREATE VIEW available_terminals AS
        SELECT a.id AS asset_id,a.version,a.name,host(a.ip) AS ip,a.environment,a.group_name,
               p.username AS login_name,p.port,p.revision
        FROM assets a JOIN ssh_profiles p ON p.asset_id=a.id
        WHERE a.lifecycle='使用中' AND p.address=a.ip AND p.verified_at IS NOT NULL
    """)
    op.execute("""
        CREATE VIEW active_grants AS
        SELECT g.id,g.asset_id,g.account_id,g.expires_at,t.revision,t.login_name,t.port
        FROM terminal_grants g JOIN accounts a ON g.account_id=a.id
        JOIN available_terminals t ON t.asset_id=g.asset_id AND t.revision=g.revision
             AND t.environment=g.environment AND t.group_name=g.group_name
        WHERE a.enabled AND a.role='operator' AND g.revoked_at IS NULL AND g.expires_at>now()
    """)
    op.execute("""
        CREATE VIEW security_events AS
        SELECT 'login-' || e.id AS id,e.created_at,'login' AS category,
               CASE WHEN e.action='登录失败' THEN '未验证' ELSE u.username END AS actor,
               e.action,coalesce(u.username,'未识别账号') AS target,NULL::bigint AS grant_id
        FROM auth_events e LEFT JOIN accounts u ON u.id=e.account_id
        UNION ALL
        SELECT 'account-' || e.id,e.created_at,'account',u.username,e.action,t.username,NULL
        FROM account_events e JOIN accounts u ON u.id=e.actor_id JOIN accounts t ON t.id=e.target_id
        UNION ALL
        SELECT 'asset-' || e.id,e.created_at,
               CASE WHEN strpos(e.action,'SSH')>0 THEN 'ssh' ELSE 'asset' END,
               u.username,e.action,a.name || ' · #' || a.id,NULL
        FROM asset_events e JOIN accounts u ON u.id=e.actor_id JOIN assets a ON a.id=e.asset_id
        UNION ALL
        SELECT 'grant-' || g.id,g.created_at,'grant',u.username,'授予终端权限',
               t.username || ' · ' || g.name || ' #' || g.asset_id,g.id
        FROM terminal_grants g JOIN accounts u ON u.id=g.granted_by JOIN accounts t ON t.id=g.account_id
        UNION ALL
        SELECT 'end-' || g.id,coalesce(g.revoked_at,g.expires_at),'grant',coalesce(u.username,'系统'),
               coalesce(g.end_reason,'终端授权到期'),t.username || ' · ' || g.name || ' #' || g.asset_id,g.id
        FROM terminal_grants g LEFT JOIN accounts u ON u.id=g.revoked_by JOIN accounts t ON t.id=g.account_id
        WHERE g.revoked_at IS NOT NULL OR g.expires_at<=now()
        UNION ALL
        SELECT 'rule-' || r.version,r.changed_at,'alert',u.username,'更新告警规则','版本 ' || r.version,NULL
        FROM alert_rules r JOIN accounts u ON u.id=r.changed_by
        UNION ALL
        SELECT 'alert-' || e.id,e.created_at,'alert',u.username,e.action,a.name || ' · 告警 #' || a.id,NULL
        FROM alert_events e JOIN accounts u ON u.id=e.actor_id JOIN alerts a ON a.id=e.alert_id
    """)


def downgrade():
    op.execute("DROP VIEW security_events,active_grants,available_terminals")
    op.drop_table("terminal_grants")
    op.drop_table("auth_events")
    op.execute("DELETE FROM sessions WHERE account_id IN (SELECT id FROM accounts WHERE role='operator')")
    op.execute("UPDATE accounts SET role='viewer' WHERE role='operator'")
    op.execute("ALTER TABLE accounts DROP CONSTRAINT accounts_role_check")
    op.execute("ALTER TABLE accounts ADD CONSTRAINT accounts_role_check CHECK (role IN ('admin','viewer'))")
