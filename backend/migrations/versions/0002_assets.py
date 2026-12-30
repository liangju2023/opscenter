"""Server inventory and its change history."""

from alembic import op

revision = "0002_assets"
down_revision = "0001_accounts"


def upgrade():
    op.execute("CREATE TABLE asset_groups (name varchar(48) PRIMARY KEY)")
    op.execute("INSERT INTO asset_groups VALUES ('未分组')")
    op.execute("""
        CREATE TABLE assets (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            name varchar(96) NOT NULL,
            ip inet NOT NULL,
            environment text NOT NULL CHECK (environment IN ('生产','预发','测试','开发','其他')),
            group_name varchar(48) NOT NULL REFERENCES asset_groups(name),
            lifecycle text NOT NULL CHECK (lifecycle IN ('使用中','维护中','已下线')),
            service varchar(96) NOT NULL DEFAULT '',
            owner varchar(64) NOT NULL DEFAULT '',
            os varchar(96) NOT NULL DEFAULT '',
            notes varchar(500) NOT NULL DEFAULT '',
            version integer NOT NULL DEFAULT 1,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE UNIQUE INDEX asset_identity ON assets(environment, lower(name))")
    op.execute("CREATE INDEX assets_by_group ON assets(group_name)")
    op.execute("""
        CREATE TABLE asset_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            asset_id bigint NOT NULL REFERENCES assets(id),
            actor_id bigint NOT NULL REFERENCES accounts(id),
            action text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX events_by_asset ON asset_events(asset_id, id DESC)")


def downgrade():
    op.drop_table("asset_events")
    op.drop_table("assets")
    op.drop_table("asset_groups")
