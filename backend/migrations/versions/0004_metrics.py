"""Per-asset reporting credentials and time series."""
from alembic import op

revision = "0004_metrics"
down_revision = "0003_ssh"


def upgrade():
    op.execute("""
        CREATE TABLE metric_sources (
            asset_id bigint PRIMARY KEY REFERENCES assets(id),
            token_digest bytea UNIQUE NOT NULL,
            enrolled_at timestamptz NOT NULL DEFAULT now(),
            last_seen timestamptz
        )
    """)
    op.execute("""
        CREATE TABLE host_metrics (
            asset_id bigint REFERENCES assets(id),
            sampled_at timestamptz NOT NULL DEFAULT now(),
            cpu double precision NOT NULL,
            cores integer NOT NULL,
            memory_total bigint NOT NULL,
            memory_available bigint NOT NULL,
            disk_total bigint NOT NULL,
            disk_free bigint NOT NULL,
            interface varchar(64) NOT NULL,
            rx bigint,
            tx bigint,
            PRIMARY KEY (asset_id, sampled_at)
        )
    """)


def downgrade():
    op.drop_table("host_metrics")
    op.drop_table("metric_sources")
