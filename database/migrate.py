"""Apply ordered SQLite schema changes under one write lock."""
import re
import sqlite3
from pathlib import Path

MIGRATIONS = Path(__file__).with_name("migrations")
MIGRATION_NAME = re.compile(r"(\d{4})_[a-z0-9_]+\.sql")


def _migration_files(directory):
    files = sorted(directory.glob("*.sql"))
    for version, path in enumerate(files, start=1):
        match = MIGRATION_NAME.fullmatch(path.name)
        if match is None or int(match[1]) != version:
            raise RuntimeError(f"Expected SQLite migration {version:04d}, found {path.name}")
    if not files:
        raise RuntimeError("No SQLite migration files found")
    return files


def _execute_sql(connection, script):
    # Execute individual statements because executescript can implicitly commit the write lock.
    pending = ""
    parts = script.split(";")
    for fragment in parts[:-1]:
        pending += fragment + ";"
        if sqlite3.complete_statement(pending):
            connection.execute(pending)
            pending = ""
    pending += parts[-1]
    if any(line.strip() and not line.lstrip().startswith("--") for line in pending.splitlines()):
        raise RuntimeError("Incomplete SQL statement in migration")


def migrate(connection, directory=MIGRATIONS):
    files = _migration_files(directory)
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        current = connection.execute("PRAGMA user_version").fetchone()[0]
        if not 0 <= current <= len(files):
            raise RuntimeError(f"Unsupported SQLite schema version {current}")
        for version, path in enumerate(files[current:], start=current + 1):
            _execute_sql(connection, path.read_text(encoding="utf-8"))
            connection.execute(f"PRAGMA user_version = {version}")
    return len(files)
