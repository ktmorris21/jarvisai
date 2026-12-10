"""Bounded simulator event persistence. No conversation text or credentials stored."""
import os
import sqlite3
from pathlib import Path
from typing import Protocol

MAX_EVENTS = 1000
FIELDS = ("command_id", "status", "reason_code", "source", "timestamp", "operation", "fault")
SCHEMA = """CREATE TABLE IF NOT EXISTS jarvis_sim_events_v1 (
    command_id TEXT PRIMARY KEY, status TEXT NOT NULL, reason_code TEXT NOT NULL,
    source TEXT NOT NULL, timestamp TEXT NOT NULL, operation TEXT NOT NULL,
    fault TEXT NOT NULL
)"""
TABLE = "jarvis_sim_events_v1"


class EventStore(Protocol):
    def append(self, event: dict) -> None: ...
    def recent(self, limit: int = 20) -> list[dict]: ...
    def get(self, command_id: str) -> dict | None: ...
    def close(self) -> None: ...


class SQLStore:
    """Fixed SQL and bound parameters only. Dedicated simulator table."""
    def __init__(self, connection, backend, placeholder):
        self.connection = connection
        self.backend = backend
        self.placeholder = placeholder
        with connection:
            connection.execute(SCHEMA)
            connection.execute(f"CREATE INDEX IF NOT EXISTS jarvis_sim_events_time_v1 ON {TABLE} (timestamp, command_id)")

    def append(self, event):
        with self.connection:
            self.connection.execute(
                f"INSERT INTO {TABLE} ({','.join(FIELDS)}) VALUES ({','.join([self.placeholder]*len(FIELDS))})",
                tuple(event[k] for k in FIELDS))
            self.connection.execute(
                f"DELETE FROM {TABLE} WHERE command_id IN (SELECT command_id FROM {TABLE} ORDER BY timestamp DESC, command_id DESC LIMIT -1 OFFSET {MAX_EVENTS})"
                if self.backend == "sqlite" else
                f"DELETE FROM {TABLE} WHERE command_id IN (SELECT command_id FROM {TABLE} ORDER BY timestamp DESC, command_id DESC OFFSET {MAX_EVENTS})")

    def recent(self, limit=20):
        limit = max(1, min(20, int(limit)))
        with self.connection:
            rows = self.connection.execute(
                f"SELECT {','.join(FIELDS)} FROM {TABLE} ORDER BY timestamp DESC, command_id DESC LIMIT {self.placeholder}",
                (limit,)).fetchall()
        return [dict(zip(FIELDS, row)) for row in reversed(rows)]

    def get(self, command_id):
        with self.connection:
            row = self.connection.execute(
                f"SELECT {','.join(FIELDS)} FROM {TABLE} WHERE command_id = {self.placeholder}",
                (command_id,)).fetchone()
        return dict(zip(FIELDS, row)) if row else None

    def close(self):
        self.connection.close()


def sqlite_store(path):
    if str(path) != ":memory:":
        path = Path(path).expanduser()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Create restrictive file; refuse an existing symlink or nonregular file.
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            import stat
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError("Simulator database must be a regular file")
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
    connection = sqlite3.connect(str(path), timeout=3)
    try:
        return SQLStore(connection, "sqlite", "?")
    except Exception:
        connection.close()
        raise


class PostgresConnection:
    """psycopg connection wrapper: transaction context does not close connection."""
    def __init__(self, connection):
        self.connection = connection
    def __enter__(self):
        self.tx = self.connection.transaction()
        self.tx.__enter__()
        return self
    def __exit__(self, *args):
        return self.tx.__exit__(*args)
    def execute(self, *args):
        return self.connection.execute(*args)
    def close(self):
        self.connection.close()


def postgres_store(dsn):
    # Optional dependency, explicitly configured separate database only.
    import psycopg
    # Fail closed before creating any tables if the configured database is not
    # the dedicated Jarvis AI database. A matching name is not a substitute for
    # the operator's separate project credentials and network boundary.
    try:
        settings = psycopg.conninfo.conninfo_to_dict(dsn)
        if settings.get("dbname") != "jarvisai":
            raise ValueError("wrong database")
        connection = psycopg.connect(
            dsn, connect_timeout=5, autocommit=True, application_name="jarvisai-simulator",
            options="-c statement_timeout=3000 -c lock_timeout=2000")
    except (ValueError, psycopg.Error):
        raise RuntimeError("Dedicated Jarvis AI PostgreSQL connection unavailable") from None
    try:
        if connection.execute("SELECT current_database()").fetchone()[0] != "jarvisai":
            raise RuntimeError("Refusing to initialize a non-Jarvis-AI database")
        return SQLStore(PostgresConnection(connection), "postgresql", "%s")
    except Exception:
        connection.close()
        raise
