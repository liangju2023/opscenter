"""Host alert rules, incidents and operator history."""
from alembic import op

revision = "0005_alerts"
down_revision = "0004_metrics"


def upgrade():
    op.execute("""
        CREATE TABLE alert_rules (
            version bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            cpu integer NOT NULL CHECK (cpu BETWEEN 1 AND 100),
            memory integer NOT NULL CHECK (memory BETWEEN 1 AND 100),
            disk integer NOT NULL CHECK (disk BETWEEN 1 AND 100),
            consecutive integer NOT NULL CHECK (consecutive BETWEEN 1 AND 10),
            timeout integer NOT NULL CHECK (timeout BETWEEN 35 AND 3600),
            changed_at timestamptz NOT NULL DEFAULT now(),
            changed_by bigint REFERENCES accounts(id)
        )
    """)
    op.execute("INSERT INTO alert_rules(cpu,memory,disk,consecutive,timeout) VALUES (90,90,90,3,60)")
    op.execute("""
        CREATE TABLE alerts (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            asset_id bigint NOT NULL REFERENCES assets(id),
            name text NOT NULL, ip inet NOT NULL, environment text NOT NULL,
            metric text NOT NULL CHECK (metric IN ('cpu','memory','disk','timeout')),
            rule_version bigint NOT NULL REFERENCES alert_rules(version),
            threshold integer NOT NULL,
            observed double precision NOT NULL,
            hits integer NOT NULL,
            triggered_at timestamptz NOT NULL DEFAULT now(),
            last_hit timestamptz NOT NULL DEFAULT now(),
            owner_id bigint REFERENCES accounts(id),
            recovered_at timestamptz,
            closed_at timestamptz,
            version bigint NOT NULL DEFAULT 1
        )
    """)
    op.execute("""CREATE UNIQUE INDEX one_active_alert ON alerts(asset_id,metric)
                  WHERE recovered_at IS NULL AND closed_at IS NULL""")
    op.execute("""
        CREATE TABLE alert_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            alert_id bigint NOT NULL REFERENCES alerts(id),
            actor_id bigint REFERENCES accounts(id),
            action text NOT NULL,
            note text NOT NULL DEFAULT '',
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX events_by_alert ON alert_events(alert_id,id)")
    op.execute("""
        CREATE VIEW alert_overview AS
        SELECT a.id,a.asset_id,a.name,host(a.ip) AS ip,a.environment,a.metric,a.threshold,
               a.observed,a.hits,a.triggered_at,a.last_hit,a.recovered_at,a.closed_at,
               a.version,a.rule_version,a.owner_id,u.username AS owner,
               CASE WHEN a.closed_at IS NOT NULL THEN 'closed'
                    WHEN a.recovered_at IS NOT NULL THEN 'recovered'
                    WHEN a.owner_id IS NOT NULL THEN 'claimed' ELSE 'pending' END AS state
        FROM alerts a LEFT JOIN accounts u ON u.id=a.owner_id
    """)


def downgrade():
    op.execute("DROP VIEW alert_overview")
    op.drop_table("alert_events")
    op.drop_table("alerts")
    op.drop_table("alert_rules")
