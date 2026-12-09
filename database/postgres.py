"""PostgreSQL connection and migration support for Intersophia."""
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

from database.migrate import _migration_files

MIGRATIONS = Path(__file__).with_name("postgres_migrations")
APPLICATION_LOCK = 0x494E544552534F50


class PostgresConnection:
    """Expose the repository's positional, parameterized SQL interface."""

    def __init__(self, dsn):
        self.raw = psycopg.connect(dsn, autocommit=True, row_factory=dict_row, connect_timeout=5,
                                   sslmode=conninfo_to_dict(dsn).get("sslmode", "verify-full"))

    def execute(self, query, parameters=None):
        if parameters is None:
            return self.raw.execute(query)
        # Repository SQL uses qmark parameters; percent characters are SQL literals.
        query = query.replace("%", "%%").replace("?", "%s")
        values = tuple(str(value) if isinstance(value, str) else value for value in parameters)
        return self.raw.execute(query, values)

    def close(self):
        self.raw.close()

    @contextmanager
    def transaction(self, *, write):
        with self.raw.transaction():
            if write:
                # Match SQLite's writer serialization for quotas and lifecycle transitions.
                self.execute("SELECT pg_advisory_xact_lock(?)", (APPLICATION_LOCK,))
            else:
                self.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            yield


def migrate(connection):
    files = _migration_files(MIGRATIONS)
    with connection.transaction(write=True):
        connection.execute(
            "CREATE TABLE IF NOT EXISTS intersophia_migrations "
            "(version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        applied = [row["version"] for row in connection.execute(
            "SELECT version FROM intersophia_migrations ORDER BY version"
        )]
        if len(applied) > len(files) or applied != list(range(1, len(applied) + 1)):
            raise RuntimeError("Unsupported PostgreSQL schema history")
        for version, path in enumerate(files[len(applied):], start=len(applied) + 1):
            connection.execute(path.read_text(encoding="utf-8"))
            connection.execute("INSERT INTO intersophia_migrations (version) VALUES (?)", (version,))
