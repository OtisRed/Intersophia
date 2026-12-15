"""SQLite migration coverage for new and existing databases."""
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

from database.migrate import MIGRATIONS, migrate


class MigrationTests(unittest.TestCase):
    def test_initializes_a_new_database_and_skips_applied_versions(self):
        with closing(sqlite3.connect(":memory:")) as connection:
            self.assertEqual(migrate(connection), 3)
            connection.execute("INSERT INTO users VALUES (1, 'sub', 'fixture@gmail.com', 'Fixture')")
            connection.commit()
            self.assertEqual(migrate(connection), 3)
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone(), (3,))
            self.assertEqual(connection.execute("SELECT id FROM users").fetchall(), [(1,)])

    def test_preserves_schema_and_rows_in_unversioned_database(self):
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.executescript((MIGRATIONS / "0001_initial.sql").read_text(encoding="utf-8"))
            connection.execute("INSERT INTO users VALUES (1, 'sub', 'fixture@gmail.com', 'Fixture')")
            connection.execute("INSERT INTO invitations VALUES ('digest', 'guest@gmail.com', 2000000000, NULL)")
            connection.commit()
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone(), (0,))
            self.assertEqual(migrate(connection), 3)
            self.assertEqual(connection.execute("SELECT * FROM invitations").fetchone(),
                             ("digest", "guest@gmail.com", 2000000000, None, None, None))
            self.assertEqual(connection.execute("SELECT id FROM users").fetchall(), [(1,)])
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_rolls_back_a_failed_migration_and_retries(self):
        with tempfile.TemporaryDirectory() as work, closing(sqlite3.connect(":memory:")) as connection:
            folder = Path(work)
            shutil.copyfile(MIGRATIONS / "0001_initial.sql", folder / "0001_initial.sql")
            self.assertEqual(migrate(connection, folder), 1)
            next_migration = folder / "0002_example.sql"
            next_migration.write_text(
                "CREATE TABLE example(id INTEGER); INSERT INTO missing VALUES (1);", encoding="utf-8",
            )
            with self.assertRaises(sqlite3.OperationalError):
                migrate(connection, folder)
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone(), (1,))
            self.assertIsNone(connection.execute("SELECT name FROM sqlite_schema WHERE name='example'").fetchone())
            next_migration.write_text(
                "CREATE TABLE example(id INTEGER); INSERT INTO example VALUES (1);", encoding="utf-8",
            )
            self.assertEqual(migrate(connection, folder), 2)
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone(), (2,))
            self.assertEqual(connection.execute("SELECT id FROM example").fetchall(), [(1,)])

    def test_refuses_a_database_from_a_newer_version(self):
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute("PRAGMA user_version = 9999")
            with self.assertRaisesRegex(RuntimeError, "Unsupported SQLite schema version 9999"):
                migrate(connection)
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone(), (9999,))
