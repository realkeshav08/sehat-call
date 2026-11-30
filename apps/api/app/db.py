from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import settings

pool: ConnectionPool | None = None


def init_pool() -> None:
    global pool
    if pool is not None:
        return
    pool = ConnectionPool(
        conninfo=settings.database_url,
        min_size=1,
        max_size=8,
        timeout=10,
        kwargs={"row_factory": dict_row, "autocommit": False},
        open=True,
    )
    # The seed script only runs for a fresh Postgres volume. Keep existing demos current.
    with get_conn() as conn:
        conn.execute(Path(__file__).with_name("migrations.sql").read_text(encoding="utf-8"))


def close_pool() -> None:
    global pool
    if pool is not None:
        try:
            pool.close()
        except Exception:
            pass
        pool = None


@contextmanager
def get_conn() -> Iterator[Connection]:
    if pool is None:
        init_pool()
    assert pool is not None
    conn = pool.getconn()
    try:
        yield conn
        if not conn.closed:
            conn.commit()
    except Exception:
        if not conn.closed:
            try:
                conn.rollback()
            except Exception:
                pass
        raise
    finally:
        try:
            pool.putconn(conn)
        except Exception:
            pass
