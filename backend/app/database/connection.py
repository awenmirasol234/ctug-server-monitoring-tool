import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


def database_path() -> Path:
    return Path(os.getenv("DATABASE_PATH", "/data/ctug-monitor.db"))


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    db_path = Path(path) if path else database_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=5000")
    return connection


@contextmanager
def connection(path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    db = connect(path)
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def apply_migrations(path: str | Path | None = None) -> None:
    migrations = Path(__file__).parent / "migrations"
    with connection(path) as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
            """
        )
        db.commit()
        applied = {
            row["version"] for row in db.execute("SELECT version FROM schema_migrations")
        }
        for migration in sorted(migrations.glob("[0-9][0-9][0-9]_*.sql")):
            if migration.name in applied:
                continue
            sql = migration.read_text(encoding="utf-8")
            try:
                db.executescript(
                    "BEGIN IMMEDIATE;\n"
                    + sql
                    + "\nINSERT INTO schema_migrations(version, applied_at) "
                    + f"VALUES ('{migration.name}', strftime('%Y-%m-%dT%H:%M:%fZ','now'));\n"
                    + "COMMIT;"
                )
            except sqlite3.Error as exc:
                if db.in_transaction:
                    db.rollback()
                raise RuntimeError(f"Failed to apply migration {migration.name}") from exc
