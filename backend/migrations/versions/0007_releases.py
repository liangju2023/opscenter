"""Immutable application artifacts and reviewed Compose deployments."""
from alembic import op

revision = "0007_releases"
down_revision = "0006_security"


def upgrade():
    op.execute("""
        CREATE TABLE release_apps (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            slug varchar(40) UNIQUE NOT NULL, name varchar(80) NOT NULL,
            repository text NOT NULL, creator_id bigint NOT NULL REFERENCES accounts(id),
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE release_artifacts (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            app_id bigint NOT NULL REFERENCES release_apps(id),
            version varchar(64) NOT NULL, git_sha text NOT NULL, image_id text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE(app_id,version), UNIQUE(app_id,image_id)
        )
    """)
    op.execute("""
        CREATE TABLE release_targets (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            app_id bigint NOT NULL REFERENCES release_apps(id),
            environment text NOT NULL CHECK (environment IN ('dev','test','stage','prod')),
            config_hash text NOT NULL, current_id bigint,
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE(app_id,environment)
        )
    """)
    op.execute("""
        CREATE TABLE releases (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            target_id bigint NOT NULL REFERENCES release_targets(id),
            artifact_id bigint NOT NULL REFERENCES release_artifacts(id),
            previous_id bigint REFERENCES releases(id),
            config_hash text NOT NULL, rollback boolean NOT NULL,
            status text NOT NULL CHECK (status IN
                ('pending','approved','running','succeeded','failed','rejected','cancelled','blocked')),
            requester_id bigint NOT NULL REFERENCES accounts(id),
            reviewer_id bigint REFERENCES accounts(id),
            note varchar(500) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("ALTER TABLE release_targets ADD FOREIGN KEY(current_id) REFERENCES releases(id)")
    op.execute("""CREATE UNIQUE INDEX one_open_release ON releases(target_id)
                  WHERE status IN ('pending','approved','running','blocked')""")
    op.execute("""
        CREATE TABLE release_logs (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            release_id bigint NOT NULL REFERENCES releases(id),
            actor_id bigint REFERENCES accounts(id),
            message text NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp()
        )
    """)
    op.execute("CREATE INDEX logs_by_release ON release_logs(release_id,id)")
    op.execute("""
        CREATE VIEW release_overview AS
        SELECT r.*,a.id AS app_id,a.name,a.slug,a.repository,t.environment,
               b.version,b.git_sha,b.image_id,previous.version AS previous_version,
               previous.image_id AS previous_image,previous.git_sha AS previous_sha,
               u.username AS requester,v.username AS reviewer
        FROM releases r JOIN release_targets t ON r.target_id=t.id
        JOIN release_apps a ON t.app_id=a.id JOIN release_artifacts b ON b.id=r.artifact_id
        LEFT JOIN releases p ON p.id=r.previous_id LEFT JOIN release_artifacts previous ON previous.id=p.artifact_id
        JOIN accounts u ON u.id=r.requester_id LEFT JOIN accounts v ON v.id=r.reviewer_id
    """)
    op.execute("ALTER VIEW security_events RENAME TO prior_security_events")
    op.execute("""
        CREATE VIEW security_events AS SELECT * FROM prior_security_events
        UNION ALL
        SELECT 'release-' || l.id,l.created_at,'release',coalesce(u.username,'本机执行器'),
               l.message,a.name || ' · ' || t.environment || ' · #' || r.id,NULL::bigint
        FROM release_logs l JOIN releases r ON r.id=l.release_id
        JOIN release_targets t ON t.id=r.target_id JOIN release_apps a ON a.id=t.app_id
        LEFT JOIN accounts u ON u.id=l.actor_id
        UNION ALL
        SELECT 'app-' || a.id,a.created_at,'release',u.username,'登记应用',a.name,NULL::bigint
        FROM release_apps a JOIN accounts u ON a.id=a.creator_id
    """)


def downgrade():
    op.execute("DROP VIEW security_events,release_overview")
    op.execute("ALTER VIEW prior_security_events RENAME TO security_events")
    op.drop_table("release_logs")
    op.execute("DROP TABLE releases,release_targets")
    op.drop_table("release_artifacts")
    op.drop_table("release_apps")
