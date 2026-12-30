import psycopg
from psycopg.rows import dict_row


def connect():
    return psycopg.connect(connect_timeout=4, row_factory=dict_row,
                           options="-c statement_timeout=5000")


def transaction():
    with connect() as db:
        yield db
