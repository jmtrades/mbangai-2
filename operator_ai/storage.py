"""SQLite connection policy for tenant, registry and sandbox data."""

import sqlite3
import time


def connect(
    path, *, readonly=False, autocommit=False, shared=False, query_seconds=None, initialize_wal=True
):
    target = path.resolve().as_uri() + "?mode=ro" if readonly else str(path)
    conn = sqlite3.connect(
        target,
        timeout=15,
        uri=readonly,
        check_same_thread=not shared,
        isolation_level=None if autocommit else "",
    )
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=15000")
        if readonly:
            conn.execute("PRAGMA query_only=ON")
        else:
            if initialize_wal and conn.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
                conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
        if query_seconds is not None:
            deadline = time.monotonic() + query_seconds
            conn.set_progress_handler(lambda: int(time.monotonic() >= deadline), 2000)
        return conn
    except BaseException:
        conn.close()
        raise
