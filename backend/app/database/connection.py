import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.database.queries import (
    DB_APPLIED_MIGRATIONS_SQL,
    DB_MIGRATION_BEGIN_SQL,
    DB_MIGRATION_COMMIT_SQL,
    DB_PRAGMA_BUSY_TIMEOUT_SQL,
    DB_PRAGMA_FOREIGN_KEYS_SQL,
    DB_PRAGMA_JOURNAL_MODE_SQL,
    DB_RECORD_MIGRATION_SQL,
    DB_SCHEMA_MIGRATIONS_SQL,
)


def database_path() -> Path:
    return Path(os.getenv("DATABASE_PATH", "/data/ctug-monitor.db"))


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    db_path = Path(path) if path else database_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute(DB_PRAGMA_JOURNAL_MODE_SQL)
    connection.execute(DB_PRAGMA_FOREIGN_KEYS_SQL)
    connection.execute(DB_PRAGMA_BUSY_TIMEOUT_SQL)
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
        db.execute(DB_SCHEMA_MIGRATIONS_SQL)
        db.commit()
        applied = {
            row["version"] for row in db.execute(DB_APPLIED_MIGRATIONS_SQL)
        }
        for migration in sorted(migrations.glob("[0-9][0-9][0-9]_*.sql")):
            if migration.name in applied:
                continue
            sql = migration.read_text(encoding="utf-8")
            try:
                db.executescript(
                    DB_MIGRATION_BEGIN_SQL
                    + sql
                    + "\n"
                    + DB_RECORD_MIGRATION_SQL.format(version=migration.name)
                    + ";\n"
                    + DB_MIGRATION_COMMIT_SQL
                )
            except sqlite3.Error as exc:
                if db.in_transaction:
                    db.rollback()
                raise RuntimeError(f"Failed to apply migration {migration.name}") from exc
