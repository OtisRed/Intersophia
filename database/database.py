"""Database connection lifecycle and schema initialization."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from flask import current_app, g

from database.migrate import migrate


def get_db():
    if "db" not in g:
        dsn = current_app.config.get("POSTGRES_DSN")
        if dsn:
            from database.postgres import PostgresConnection

            connection = PostgresConnection(dsn)
        else:
            connection = sqlite3.connect(current_app.config["DATABASE"], timeout=5)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
        g.db = connection
    return g.db


def close_db(_error):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


@contextmanager
def transaction(connection, *, write=False):
    if not isinstance(connection, sqlite3.Connection):
        with connection.transaction(write=write):
            yield
        return
    with connection:
        connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield


def initialize_db():
    if current_app.config.get("POSTGRES_DSN"):
        from database.postgres import migrate as migrate_postgres

        migrate_postgres(get_db())
    else:
        Path(current_app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
        migrate(get_db())


def check_schema(connection):
    connection.execute("SELECT count(*) FROM welcome_acknowledgements").fetchone()
    connection.execute("SELECT role FROM user_access LIMIT 1").fetchone()
    connection.execute("SELECT digest FROM invitation_revocations LIMIT 1").fetchone()
    connection.execute("SELECT id FROM annotations LIMIT 1").fetchone()
    connection.execute("SELECT id FROM annotation_replies LIMIT 1").fetchone()
    connection.execute("SELECT annotation_id FROM annotation_closures LIMIT 1").fetchone()
    connection.execute("SELECT annotation_id FROM annotation_publications LIMIT 1").fetchone()
    connection.execute("SELECT id FROM meeting_topics LIMIT 1").fetchone()
    connection.execute("SELECT topic_id FROM meeting_topic_likes LIMIT 1").fetchone()
    connection.execute("SELECT topic_id FROM meeting_topic_states LIMIT 1").fetchone()
    connection.execute("SELECT topic_id FROM meeting_topic_publications LIMIT 1").fetchone()
    connection.execute("SELECT topic_id FROM meeting_topic_attachments LIMIT 1").fetchone()
    connection.execute("SELECT user_id FROM member_profiles LIMIT 1").fetchone()
