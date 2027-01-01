"""Individual SSH identities bound to inventory entries."""
from alembic import op

revision = "0003_ssh"
down_revision = "0002_assets"


def upgrade():
    op.execute("""
        CREATE TABLE ssh_profiles (
            asset_id bigint PRIMARY KEY REFERENCES assets(id),
            revision uuid NOT NULL,
            address inet NOT NULL,
            username varchar(64) NOT NULL,
            port integer NOT NULL CHECK (port BETWEEN 1 AND 65535),
            host_key text NOT NULL,
            public_key text NOT NULL,
            sealed_key bytea NOT NULL,
            verified_at timestamptz,
            last_result text,
            checked_at timestamptz
        )
    """)


def downgrade():
    op.drop_table("ssh_profiles")
