"""Audit read-only alert analyses without storing prompts or model responses."""
from alembic import op

revision = "0009_analysis"
down_revision = "0008_delivery"


def upgrade():
    op.execute("""
        CREATE TABLE analysis_requests (
            request_id uuid PRIMARY KEY, actor_id bigint NOT NULL REFERENCES accounts(id),
            alert_id bigint NOT NULL REFERENCES alerts(id), model varchar(128) NOT NULL,
            outcome text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
            finished_at timestamptz
        );
        CREATE INDEX analysis_by_actor ON analysis_requests(actor_id,created_at DESC);
        ALTER VIEW security_events RENAME TO prior_analysis_events;
        CREATE VIEW security_events AS SELECT * FROM prior_analysis_events
          UNION ALL SELECT 'analysis-' || r.request_id,r.created_at,'analysis',a.username,
            '分析告警 #' || r.alert_id || ' · ' || r.outcome, r.model || ' · ' || r.request_id,NULL::bigint
          FROM analysis_requests r JOIN accounts a ON a.id=r.actor_id;
    """)


def downgrade():
    op.execute("DROP VIEW security_events")
    op.execute("ALTER VIEW prior_analysis_events RENAME TO security_events")
    op.drop_table("analysis_requests")
