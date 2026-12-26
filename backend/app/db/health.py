import os

import psycopg


def database_ready() -> bool:
    if not os.getenv("PGHOST"):
        return False
    try:
        # libpq reads PGHOST, PGPORT, PGUSER, PGDATABASE and PGPASSWORD.
        with psycopg.connect(connect_timeout=3, options="-c statement_timeout=2000") as db:
            return db.execute("SELECT 1").fetchone() == (1,)
    except psycopg.Error:
        return False
