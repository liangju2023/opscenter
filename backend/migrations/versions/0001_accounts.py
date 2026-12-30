"""Accounts, single-use setup and revocable sessions."""

from alembic import op

revision = "0001_accounts"
down_revision = None


def upgrade():
    op.execute("""
        CREATE TABLE accounts (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            username varchar(32) NOT NULL UNIQUE,
            password_hash text NOT NULL,
            role text NOT NULL CHECK (role IN ('admin','viewer')),
            enabled boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now(),
            last_login timestamptz
        )
    """)
    op.execute("""
        CREATE TABLE sessions (
            digest bytea PRIMARY KEY,
            account_id bigint NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            expires_at timestamptz NOT NULL
        )
    """)
    op.execute("CREATE INDEX sessions_account ON sessions(account_id)")
    op.execute("""
        CREATE TABLE setup_code (
            singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
            digest bytea NOT NULL,
            expires_at timestamptz NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE account_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            actor_id bigint NOT NULL REFERENCES accounts(id),
            target_id bigint NOT NULL REFERENCES accounts(id),
            action text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade():
    for table in ("account_events", "setup_code", "sessions", "accounts"):
        op.drop_table(table)
