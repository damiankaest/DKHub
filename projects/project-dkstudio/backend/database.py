"""Use the PostgreSQL connection settings supplied by DKForge through libpq."""

from functools import cache
from pathlib import Path

import psycopg
from psycopg.rows import dict_row


@cache
def ensure_schema():
    # Initialize once per worker. If PostgreSQL starts later, the next request retries.
    with psycopg.connect(connect_timeout=3) as db:
        db.execute("SELECT pg_advisory_xact_lock(10430731)")
        db.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        db.execute(Path(__file__).with_name("film.sql").read_text(encoding="utf-8"))


def connect():
    ensure_schema()
    return psycopg.connect(connect_timeout=3, row_factory=dict_row)
