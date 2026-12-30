import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.database.connection import apply_migrations, connection
from app.database.queries import (
    DB_APPLIED_MIGRATIONS_SQL,
    TEST_BAD_MIGRATION_SQL,
    TEST_BROKEN_TABLE_LOOKUP_SQL,
    TEST_FAILED_MIGRATION_LOOKUP_SQL,
    TEST_SCHEMA_TABLES_SQL,
)


class MigrationTests(unittest.TestCase):
    def test_migrations_apply_once_and_create_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.db"
            apply_migrations(path)
            apply_migrations(path)

            with connection(path) as db:
                versions = db.execute(DB_APPLIED_MIGRATIONS_SQL).fetchall()
                tables = {
                    row["name"]
                    for row in db.execute(TEST_SCHEMA_TABLES_SQL)
                }

            self.assertEqual(
                [row["version"] for row in versions],
                [
                    "001_initial.sql",
                    "002_metric_sources.sql",
                    "003_service_body.sql",
                    "004_alert_targets.sql",
                    "005_metric_rollups.sql",
                ],
            )
            self.assertTrue({"metric_samples", "monitored_services", "alert_events"} <= tables)

    def test_failed_migration_does_not_record_version(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.db"
            migrations = Path(__file__).parents[1] / "app" / "database" / "migrations"
            bad = migrations / "999_bad_test.sql"
            bad.write_text(TEST_BAD_MIGRATION_SQL, encoding="utf-8")
            try:
                with self.assertRaises(RuntimeError):
                    apply_migrations(path)
                with connection(path) as db:
                    row = db.execute(TEST_FAILED_MIGRATION_LOOKUP_SQL, (bad.name,)).fetchone()
                    table = db.execute(TEST_BROKEN_TABLE_LOOKUP_SQL).fetchone()
                self.assertIsNone(row)
                self.assertIsNone(table)
            finally:
                bad.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
