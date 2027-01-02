"""Trusted Git sources, build queue and remote Compose destinations."""
from alembic import op

revision = "0008_delivery"
down_revision = "0007_releases"


def upgrade():
    op.execute("""
        ALTER TABLE release_targets ADD COLUMN docker_context varchar(64) NOT NULL DEFAULT '';
        ALTER TABLE releases ADD COLUMN docker_context varchar(64) NOT NULL DEFAULT '';
        ALTER VIEW release_overview RENAME TO local_release_overview;
        CREATE VIEW release_overview AS
            SELECT v.*, r.docker_context FROM local_release_overview v JOIN releases r ON v.id=r.id;
        CREATE TABLE release_sources (
            app_id bigint PRIMARY KEY REFERENCES release_apps(id),
            directory text NOT NULL, branch varchar(100) NOT NULL,
            local_only boolean NOT NULL, auto_build boolean NOT NULL,
            revision integer NOT NULL DEFAULT 1,
            last_check timestamptz, issue text
        );
        CREATE TABLE release_builds (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            app_id bigint NOT NULL REFERENCES release_apps(id),
            branch varchar(100) NOT NULL,
            requester_id bigint REFERENCES accounts(id),
            status text NOT NULL CHECK (status IN ('queued','running','succeeded','failed','cancelled')),
            git_sha text, artifact_id bigint REFERENCES release_artifacts(id),
            message text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE UNIQUE INDEX one_active_build ON release_builds(app_id) WHERE status IN ('queued','running');
        CREATE INDEX builds_by_app ON release_builds(app_id,id DESC);
        ALTER VIEW security_events RENAME TO prior_delivery_events;
        CREATE VIEW security_events AS SELECT * FROM prior_delivery_events
            UNION ALL SELECT 'build-' || b.id,b.updated_at,'release',coalesce(u.username,'构建执行器'),
            'Git 构建 · ' || b.message,a.name || ' · ' || b.branch || ' · #' || b.id,NULL::bigint
            FROM release_builds b JOIN release_apps a ON a.id=b.app_id
            LEFT JOIN accounts u ON u.id=b.requester_id;
    """)


def downgrade():
    op.execute("""
        DROP VIEW security_events,release_overview;
        ALTER VIEW prior_delivery_events RENAME TO security_events;
        ALTER VIEW local_release_overview RENAME TO release_overview;
        DROP TABLE release_builds,release_sources;
        ALTER TABLE releases DROP COLUMN docker_context;
        ALTER TABLE release_targets DROP COLUMN docker_context;
    """)
