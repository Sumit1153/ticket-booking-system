"""One shared pool of PostgreSQL connections."""
import os
from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/tickets"
)

# `with pool.connection() as conn:` is ONE transaction:
# it commits if the block finishes, and rolls back if an error is raised.
pool = ConnectionPool(
    DATABASE_URL, min_size=1, max_size=20, open=False, kwargs={"row_factory": dict_row}
)


def create_tables() -> None:
    sql = (Path(__file__).parent.parent / "db" / "schema.sql").read_text()
    with pool.connection() as conn:
        conn.execute(sql)
