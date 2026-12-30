import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from app.auth import hash_password, issue_session, valid_session, validate_config, verify_password
from app.database.connection import apply_migrations, connection
from app.database.queries import (
    TEST_ALERT_COUNT_SQL,
    TEST_ALERT_RULE_INSERT_SQL,
    TEST_ALERT_STATUS_SQL,
    TEST_METRIC_ALERT_INSERT_SQL,
    TEST_METRIC_COUNT_SQL,
    TEST_METRIC_INSERT_SQL,
    TEST_METRIC_ROLLUP_INSERT_SQL,
    TEST_METRIC_ROLLUP_RESULT_SQL,
)
from app.services.alerting import evaluate, pending_since
from app.services.health_checks import _resolve_public, check_service, validate_url
from urllib.parse import urlsplit
from app.services.metrics import history, save_metrics
from app.services.retention import run_retention


class MetricServiceTests(unittest.TestCase):
    def test_history_downsamples_and_keeps_bounds(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"DATABASE_PATH": str(Path(directory) / "db.sqlite")}):
            apply_migrations()
            now = datetime.now(timezone.utc)
            save_metrics([
                {
                    "name": "cpu.usage_percent", "value": index % 100, "unit": "percent",
                    "source_id": "cpu", "recorded_at": (now - timedelta(seconds=600 - index)).isoformat().replace("+00:00", "Z"),
                }
                for index in range(600)
            ])
            samples = history("cpu.usage_percent", (now - timedelta(minutes=15)).isoformat().replace("+00:00", "Z"), 60)
            self.assertLessEqual(len(samples), 60)
            self.assertTrue(all("min_value" in sample for sample in samples))

    def test_retention_deletes_old_rows_in_batches_and_keeps_recent(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"DATABASE_PATH": str(Path(directory) / "db.sqlite")}):
            apply_migrations()
            old = (datetime.now(timezone.utc) - timedelta(days=20)).isoformat().replace("+00:00", "Z")
            fresh = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            with connection() as db:
                db.executemany(TEST_METRIC_INSERT_SQL, [(old,)] * 5 + [(fresh,)])
            removed = run_retention(batch_size=2)
            with connection() as db:
                count = db.execute(TEST_METRIC_COUNT_SQL).fetchone()[0]
            self.assertGreaterEqual(removed, 5)
            self.assertEqual(count, 1)

    def test_retention_preserves_old_metrics_as_hourly_rollups(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"DATABASE_PATH": str(Path(directory) / "db.sqlite")}):
            apply_migrations()
            old = (datetime.now(timezone.utc) - timedelta(days=15)).isoformat().replace("+00:00", "Z")
            with connection() as db:
                db.executemany(TEST_METRIC_ROLLUP_INSERT_SQL, [(20, old), (40, old)])
            run_retention()
            with connection() as db:
                row = db.execute(TEST_METRIC_ROLLUP_RESULT_SQL).fetchone()
            self.assertEqual(tuple(row), (30.0, 20.0, 40.0, 2))
            samples = history("cpu.usage_percent", (datetime.now(timezone.utc) - timedelta(days=30)).isoformat().replace("+00:00", "Z"), 100)
            self.assertEqual(len(samples), 1)
            self.assertEqual(samples[0]["metric_value"], 30.0)

    def test_alert_duration_trigger_resolve_and_missing_metric(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"DATABASE_PATH": str(Path(directory) / "db.sqlite")}):
            apply_migrations()
            pending_since.clear()
            now = datetime.now(timezone.utc)
            with connection() as db:
                db.execute(TEST_ALERT_RULE_INSERT_SQL, (now.isoformat(), now.isoformat()))
            save_metrics([{"name": "cpu.usage_percent", "value": 95, "unit": "percent", "source_id": "cpu"}])
            evaluate(now)
            evaluate(now + timedelta(seconds=9))
            with connection() as db:
                self.assertEqual(db.execute(TEST_ALERT_COUNT_SQL).fetchone()[0], 0)
            evaluate(now + timedelta(seconds=11))
            with connection() as db:
                self.assertEqual(db.execute(TEST_ALERT_STATUS_SQL).fetchone()["status"], "active")
            with connection() as db:
                db.execute(TEST_METRIC_ALERT_INSERT_SQL, ((now + timedelta(seconds=12)).isoformat(),))
            evaluate(now + timedelta(seconds=13))
            with connection() as db:
                self.assertEqual(db.execute(TEST_ALERT_STATUS_SQL).fetchone()["status"], "resolved")


class HealthCheckTests(unittest.TestCase):
    def test_auth_configuration_requires_hash_secret_and_valid_intervals(self):
        values = {
            "AUTH_USERNAME": "admin",
            "AUTH_PASSWORD_HASH": hash_password("secret"),
            "AUTH_SESSION_SECRET": "s" * 40,
            "CPU_INTERVAL_SECONDS": "5",
        }
        with patch.dict(os.environ, values, clear=True):
            validate_config()
        with patch.dict(os.environ, {**values, "CPU_INTERVAL_SECONDS": "bad"}, clear=True):
            with self.assertRaises(RuntimeError):
                validate_config()

    def test_password_hash_and_signed_session_validation(self):
        encoded = hash_password("correct horse", b"0123456789abcdef")
        self.assertTrue(verify_password("correct horse", encoded))
        self.assertFalse(verify_password("wrong", encoded))
        token = issue_session("admin", "x" * 40, now=1000)
        self.assertTrue(valid_session(token, "admin", "x" * 40, now=1001))
        self.assertFalse(valid_session(token, "other", "x" * 40, now=1001))
        self.assertFalse(valid_session(token, "admin", "bad", now=1001))
        self.assertFalse(valid_session(token, "admin", "x" * 40, now=1000 + 12 * 60 * 60))

    def test_url_validation_allows_local_by_default_and_blocks_when_disabled(self):
        resolver = lambda *args, **kwargs: [(None, None, None, None, ("8.8.8.8", 80))]
        self.assertEqual(validate_url("https://example.com/health", resolver), "https://example.com/health")
        self.assertEqual(validate_url("http://localhost:4000/", resolver), "http://localhost:4000/")
        self.assertEqual(validate_url("http://127.0.0.1:4000/health"), "http://127.0.0.1:4000/health")
        with patch.dict(os.environ, {"HEALTH_CHECK_ALLOW_LOCAL": "false"}):
            with self.assertRaises(ValueError):
                validate_url("http://127.0.0.1/health")
            with self.assertRaises(ValueError):
                validate_url("http://localhost:4000/", resolver)
        with self.assertRaises(ValueError):
            validate_url("ftp://example.com/", resolver)

    def test_localhost_routes_through_host_docker_internal_when_available(self):
        def resolver(host, port, **kwargs):
            if host == "host.docker.internal":
                return [(None, None, None, None, ("172.17.0.1", port))]
            return [(None, None, None, None, ("127.0.0.1", port))]

        parsed, ip = _resolve_public("http://localhost:4000/", resolver=resolver, route_localhost=True)
        self.assertEqual(parsed.netloc, "localhost:4000")
        self.assertEqual(ip, "172.17.0.1")

    def test_check_handles_unexpected_status_and_does_not_follow_redirects(self):
        class Response:
            status = 503

            def read(self, size):
                return b"unavailable"

            def close(self):
                pass

        class Client:
            def request(self, *args, **kwargs):
                pass

            def getresponse(self):
                return Response()

            def close(self):
                pass

        with patch("app.services.health_checks._resolve_public", return_value=(urlsplit("https://example.com"), "8.8.8.8")), patch("app.services.health_checks._PinnedHTTPS", return_value=Client()):
            result = check_service("https://example.com", 2, "200")
        self.assertEqual(result["status"], "down")
        self.assertEqual(result["status_code"], 503)


if __name__ == "__main__":
    unittest.main()
