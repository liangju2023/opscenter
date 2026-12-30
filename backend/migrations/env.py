from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

# psycopg reads the same PG* environment variables as the application.
engine = create_engine("postgresql+psycopg://", poolclass=NullPool)
with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        connection.exec_driver_sql("SELECT pg_advisory_xact_lock(6282047)")
        context.run_migrations()
