"""Create and rotate a PostgreSQL snapshot of Intersophia dev."""
import logging
import os
import re
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

BACKUP_DIR = Path("/var/backups/intersophia-accounts/postgresql")
PG_BIN = Path("/usr/lib/postgresql/18/bin")
SNAPSHOT = re.compile(r"intersophia-dev-\d{4}-\d{2}-\d{2}T\d{6}Z\.dump")
RETENTION_SECONDS = 14 * 24 * 60 * 60
PG_OPTIONS = {
    "application_name": "PGAPPNAME",
    "connect_timeout": "PGCONNECT_TIMEOUT",
    "sslcertmode": "PGSSLCERTMODE",
    "sslmode": "PGSSLMODE",
    "sslrootcert": "PGSSLROOTCERT",
}


def prune_backups(directory, cutoff):
    removed = 0
    for backup in directory.iterdir():
        if (SNAPSHOT.fullmatch(backup.name) and not backup.is_symlink()
                and backup.is_file() and backup.stat().st_mtime <= cutoff):
            backup.unlink()
            removed += 1
    return removed


def main():
    dsn = os.environ.get("INTERSOPHIA_POSTGRES_DSN", "")
    try:
        connection = urlsplit(dsn)
        options = parse_qs(connection.query, keep_blank_values=True)
        port = connection.port or 5432
    except ValueError:
        raise SystemExit("Invalid staging PostgreSQL configuration.") from None
    if (connection.scheme not in {"postgres", "postgresql"} or not connection.hostname
            or connection.path != "/intersophia_dev" or options.get("sslmode") != ["verify-full"]
            or not connection.username or not connection.password
            or options.keys() - PG_OPTIONS.keys()
            or any(len(values) != 1 for values in options.values())):
        raise SystemExit("Expected intersophia_dev over verified PostgreSQL TLS.")

    env = {
        "PGHOST": connection.hostname,
        "PGPORT": str(port),
        "PGDATABASE": "intersophia_dev",
        "PGUSER": unquote(connection.username),
        "PGPASSWORD": unquote(connection.password),
        "PGCONNECT_TIMEOUT": "15",
    }
    env.update({PG_OPTIONS[key]: values[0] for key, values in options.items()})
    name = datetime.now(timezone.utc).strftime("intersophia-dev-%Y-%m-%dT%H%M%SZ.dump")
    destination = BACKUP_DIR / name
    with tempfile.NamedTemporaryFile(dir=BACKUP_DIR, prefix=".incomplete-") as snapshot:
        result = subprocess.run(
            [PG_BIN / "pg_dump", "--no-password", "--format=custom"],
            env=env, stdout=snapshot, stderr=subprocess.PIPE,
        )
        if result.returncode or not Path(snapshot.name).stat().st_size:
            raise SystemExit("pg_dump failed or produced an empty snapshot.")
        with tempfile.TemporaryFile() as catalog:
            result = subprocess.run(
                [PG_BIN / "pg_restore", "--list", snapshot.name], env={},
                stdout=catalog, stderr=subprocess.PIPE,
            )
            if result.returncode or not catalog.tell():
                raise SystemExit("pg_restore could not validate the snapshot catalog.")
        os.fsync(snapshot.fileno())
        # Publish only a validated file. The temporary path is removed on exit.
        os.link(snapshot.name, destination)
    removed = prune_backups(BACKUP_DIR, time.time() - RETENTION_SECONDS)
    logging.warning("Validated %s (%d bytes); removed %d expired snapshots.",
                    destination.name, destination.stat().st_size, removed)


if __name__ == "__main__":
    main()
