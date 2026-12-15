"""Copy a consistent SQLite snapshot into an empty Intersophia PostgreSQL database."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import os
from pathlib import Path
import pickle
import sqlite3

from psycopg import sql
from psycopg.rows import tuple_row

from database.postgres import PostgresConnection, migrate

TABLES = (
    "users", "member_profiles", "user_access", "welcome_acknowledgements",
    "invitations", "invitation_issuers", "invitation_revocations",
    "meeting_topics", "meeting_topic_likes", "meeting_topic_states",
    "meeting_topic_publications", "meeting_topic_attachments",
    "annotations", "annotation_replies", "annotation_closures", "annotation_publications",
    "declarations",
)
IDENTITY_TABLES = ("users", "meeting_topics", "annotations", "annotation_replies")


def _fingerprint(row):
    return sha256(pickle.dumps(tuple(row), protocol=4)).digest()


def _columns(connection, table):
    return [column[1] for column in connection.execute(f"PRAGMA table_info({table})")]


def _copy_table(source, destination, table):
    columns = _columns(source, table)
    fields = sql.SQL(", ").join(map(sql.Identifier, columns))
    name = sql.Identifier(table)
    expected = Counter()
    with destination.raw.cursor() as cursor:
        with cursor.copy(sql.SQL("COPY {} ({}) FROM STDIN").format(name, fields)) as writer:
            for row in source.execute(f'SELECT * FROM "{table}"'):
                writer.write_row(row)
                expected[_fingerprint(row)] += 1
    with destination.raw.cursor(name="intersophia_copy_check", row_factory=tuple_row) as cursor:
        cursor.execute(sql.SQL("SELECT {} FROM {}").format(fields, name))
        actual = Counter(map(_fingerprint, cursor))
    if actual != expected:
        raise RuntimeError(f"Data verification failed for {table}")
    return expected.total()


def transfer(source_path, target, expected_database):
    with closing(sqlite3.connect(Path(source_path).resolve().as_uri() + "?mode=ro", uri=True)) as source:
        source.execute("BEGIN")
        if source.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise RuntimeError("The source must use Intersophia SQLite schema version 1")
        if source.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError("SQLite integrity check failed")
        if source.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise RuntimeError("SQLite foreign key check failed")
        existing = {row[0] for row in source.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )}
        if existing != set(TABLES):
            raise RuntimeError("Source tables differ from the supported SQLite schema")
        if target.execute("SELECT current_database() AS name").fetchone()["name"] != expected_database:
            raise RuntimeError("Connected PostgreSQL database differs from the requested destination")
        with target.transaction(write=True):
            existing_target = {row["tablename"] for row in target.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname=current_schema()"
            )}
            if existing_target and existing_target != {*TABLES, "intersophia_migrations"}:
                raise RuntimeError("Destination contains tables outside the Intersophia schema")
            migrate(target)
            with target.raw.cursor() as cursor:
                for table in TABLES:
                    cursor.execute(sql.SQL("SELECT 1 FROM {} LIMIT 1").format(sql.Identifier(table)))
                    if cursor.fetchone() is not None:
                        raise RuntimeError(f"Destination is not empty: {table}")
            counts = {table: _copy_table(source, target, table) for table in TABLES}
            for table in IDENTITY_TABLES:
                name = sql.Identifier(table)
                target.raw.execute(
                    sql.SQL("SELECT setval(pg_get_serial_sequence(%s, 'id'), "
                            "COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) FROM {}").format(name),
                    (table,),
                )
            return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--target-database", required=True, help="Name of the dedicated PostgreSQL database")
    options = parser.parse_args()
    dsn = os.environ.get("INTERSOPHIA_POSTGRES_DSN")
    if not dsn:
        parser.error("Configure INTERSOPHIA_POSTGRES_DSN in the environment")
    with closing(PostgresConnection(dsn)) as connection:
        counts = transfer(options.snapshot, connection, options.target_database)
    print(f"Verified {sum(counts.values())} rows across {len(counts)} tables.")


if __name__ == "__main__":
    main()
