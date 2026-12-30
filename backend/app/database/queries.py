"""Centralized SQL statements used by the application and tests."""

DB_SCHEMA_MIGRATIONS_SQL = """CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL
)"""
DB_APPLIED_MIGRATIONS_SQL = "SELECT version FROM schema_migrations"
DB_RECORD_MIGRATION_SQL = (
    "INSERT INTO schema_migrations(version, applied_at) "
    "VALUES ('{version}', strftime('%Y-%m-%dT%H:%M:%fZ','now'))"
)
DB_HEALTH_CHECK_SQL = "SELECT 1"
DB_LATEST_SCHEMA_VERSION_SQL = "SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1"
DB_PRAGMA_JOURNAL_MODE_SQL = "PRAGMA journal_mode=WAL"
DB_PRAGMA_FOREIGN_KEYS_SQL = "PRAGMA foreign_keys=ON"
DB_PRAGMA_BUSY_TIMEOUT_SQL = "PRAGMA busy_timeout=5000"
DB_MIGRATION_BEGIN_SQL = "BEGIN IMMEDIATE;\n"
DB_MIGRATION_COMMIT_SQL = "\nCOMMIT;"

SERVICE_SUMMARY_SQL = """SELECT service.*, check_result.status, check_result.checked_at, check_result.response_time_ms
FROM monitored_services service LEFT JOIN service_checks check_result
ON check_result.id = (SELECT MAX(id) FROM service_checks WHERE service_id = service.id)
ORDER BY service.id"""
SERVICE_RECENT_CHECKS_SQL = "SELECT status FROM service_checks WHERE service_id = ? ORDER BY id DESC LIMIT 100"
SERVICE_COUNT_SQL = "SELECT COUNT(*) FROM monitored_services"
SERVICE_INSERT_SQL = """INSERT INTO monitored_services(name, url, enabled, interval_seconds, timeout_seconds,
expected_status, created_at, updated_at, expected_body) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"""
SERVICE_GET_SQL = "SELECT * FROM monitored_services WHERE id = ?"
SERVICE_UPDATE_SQL = """UPDATE monitored_services SET name=?, url=?, enabled=?, interval_seconds=?, timeout_seconds=?,
expected_status=?, expected_body=?, updated_at=? WHERE id=?"""
SERVICE_DELETE_SQL = "DELETE FROM monitored_services WHERE id = ?"
SERVICE_EXISTS_SQL = "SELECT 1 FROM monitored_services WHERE id = ?"
SERVICE_HISTORY_SQL = """SELECT status, status_code, response_time_ms, error_message, checked_at FROM service_checks
WHERE service_id = ? ORDER BY checked_at DESC LIMIT ?"""

ALERT_RULES_LIST_SQL = "SELECT * FROM alert_rules ORDER BY id"
ALERT_RULE_INSERT_SQL = """INSERT INTO alert_rules(name, metric_name, operator, threshold, duration_seconds, severity,
enabled, created_at, updated_at, target) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""
ALERT_RULE_GET_SQL = "SELECT * FROM alert_rules WHERE id = ?"
ALERT_RULE_UPDATE_SQL = """UPDATE alert_rules SET name=?, metric_name=?, operator=?, threshold=?, duration_seconds=?,
severity=?, enabled=?, updated_at=?, target=? WHERE id=?"""
ALERT_RULE_DELETE_SQL = "DELETE FROM alert_rules WHERE id = ?"
ALERTS_RESOLVE_RULE_SQL = """UPDATE alert_events SET status='resolved', resolved_at=?, last_updated_at=?
WHERE rule_id=? AND status='active'"""
ALERTS_LIST_SQL = "SELECT * FROM alert_events ORDER BY triggered_at DESC LIMIT ? OFFSET ?"
EVENTS_LIST_SQL = "SELECT * FROM system_events ORDER BY recorded_at DESC LIMIT ? OFFSET ?"

METRIC_INSERT_SQL = """INSERT INTO metric_samples(metric_name, metric_value, unit, source_id, recorded_at)
VALUES (?, ?, ?, ?, ?)"""
METRIC_LATEST_FILTERED_SQL = """SELECT m.metric_name, m.metric_value, m.unit, m.source_id, m.recorded_at
FROM metric_samples m JOIN (
    SELECT metric_name, source_id, MAX(id) AS id FROM metric_samples
    WHERE metric_name IN ({marks}) GROUP BY metric_name, source_id
) latest ON latest.id = m.id ORDER BY m.metric_name"""
METRIC_LATEST_ALL_SQL = """SELECT m.metric_name, m.metric_value, m.unit, m.source_id, m.recorded_at
FROM metric_samples m JOIN (
    SELECT metric_name, source_id, MAX(id) AS id FROM metric_samples
    GROUP BY metric_name, source_id
) latest ON latest.id = m.id ORDER BY m.metric_name"""
METRIC_ROLLUP_HISTORY_SQL = """SELECT metric_name, SUM(avg_value * sample_count) / SUM(sample_count) AS metric_value,
unit, NULLIF(source_id, '') AS source_id, MIN(bucket_start) AS recorded_at,
MIN(min_value) AS min_value, MAX(max_value) AS max_value, SUM(sample_count) AS sample_count
FROM metric_rollups WHERE category='host' AND metric_name=? AND bucket_start < ? AND bucket_start >= ?
GROUP BY source_id, CAST(strftime('%s', bucket_start) AS INTEGER) / ?
ORDER BY recorded_at"""
METRIC_COUNT_SINCE_SQL = "SELECT COUNT(*) FROM metric_samples WHERE metric_name = ? AND recorded_at >= ?"
METRIC_HISTORY_RAW_SQL = """SELECT metric_name, metric_value, unit, source_id, recorded_at FROM metric_samples
WHERE metric_name = ? AND recorded_at >= ? ORDER BY recorded_at"""
METRIC_HISTORY_DOWNSAMPLED_SQL = """SELECT metric_name, AVG(metric_value) AS metric_value, unit, source_id,
MIN(recorded_at) AS recorded_at, MIN(metric_value) AS min_value, MAX(metric_value) AS max_value
FROM metric_samples WHERE metric_name = ? AND recorded_at >= ?
GROUP BY source_id, CAST(strftime('%s', recorded_at) AS INTEGER) / ?
ORDER BY recorded_at"""
TABLE_HISTORY_COUNT_SQL = "SELECT COUNT(*) FROM {table} WHERE metric_name=? AND recorded_at>=?"
TABLE_HISTORY_RAW_SQL = "SELECT * FROM {table} WHERE metric_name=? AND recorded_at>=? ORDER BY recorded_at"
TABLE_HISTORY_DOWNSAMPLED_SQL = """SELECT {keys}, metric_name, AVG(metric_value) AS metric_value,
MIN(metric_value) AS min_value, MAX(metric_value) AS max_value, unit, MIN(recorded_at) AS recorded_at
FROM {table} WHERE metric_name=? AND recorded_at>=?
GROUP BY {keys}, CAST(strftime('%s', recorded_at) AS INTEGER) / ?
ORDER BY recorded_at LIMIT ?"""
TABLE_LATEST_SQL = """SELECT sample.* FROM {table} sample JOIN (
SELECT {keys}, MAX(id) AS id FROM {table} GROUP BY {keys}
) latest ON latest.id = sample.id"""
CONTAINER_HISTORY_SQL = """SELECT metric_name, metric_value, unit, recorded_at FROM container_samples
WHERE container_id = ? ORDER BY recorded_at DESC LIMIT ?"""

NETWORK_SAMPLES_INSERT_SQL = """INSERT INTO network_samples(interface, metric_name, metric_value, unit, recorded_at)
VALUES (?, ?, ?, ?, ?)"""
DISK_SAMPLES_INSERT_SQL = """INSERT INTO disk_samples(device, mount_point, metric_name, metric_value, unit, recorded_at)
VALUES (?, ?, ?, ?, ?, ?)"""
CONTAINER_SAMPLES_INSERT_SQL = """INSERT INTO container_samples(container_id, container_name, metric_name,
metric_value, unit, recorded_at) VALUES (?, ?, ?, ?, ?, ?)"""
CONTAINER_CHANGE_EVENT_INSERT_SQL = """INSERT INTO system_events(event_type, severity, message, details, recorded_at)
VALUES ('container_change', ?, ?, ?, ?)"""
SERVICES_DUE_SQL = """SELECT service.*, MAX(checks.checked_at) AS last_checked,
(SELECT status FROM service_checks WHERE service_id=service.id ORDER BY id DESC LIMIT 1) AS last_status
FROM monitored_services service LEFT JOIN service_checks checks ON checks.service_id = service.id
WHERE service.enabled = 1 GROUP BY service.id ORDER BY service.id LIMIT 100"""
SERVICE_CHECK_INSERT_SQL = """INSERT INTO service_checks(service_id, status, status_code, response_time_ms,
error_message, checked_at) VALUES (?, ?, ?, ?, ?, ?)"""
SERVICE_STATE_CHANGE_EVENT_INSERT_SQL = """INSERT INTO system_events(event_type, severity, message, details, recorded_at)
VALUES ('service_state_change', ?, ?, ?, ?)"""
COLLECTOR_EVENT_INSERT_SQL = """INSERT INTO system_events(event_type, severity, message, details, recorded_at)
VALUES (?, ?, ?, ?, ?)"""

SERVICE_ALERT_TARGETS_SQL = """SELECT service.id, check_result.status FROM monitored_services service
JOIN service_checks check_result ON check_result.id =
(SELECT MAX(id) FROM service_checks WHERE service_id = service.id)
WHERE service.enabled = 1"""
ALERT_RULES_ALL_SQL = "SELECT * FROM alert_rules"
ALERTS_RESOLVE_DISABLED_RULE_SQL = """UPDATE alert_events SET status='resolved', resolved_at=?, last_updated_at=?
WHERE rule_id=? AND status='active'"""
ALERT_ACTIVE_TARGET_SQL = """SELECT id FROM alert_events
WHERE rule_id = ? AND target = ? AND status = 'active' LIMIT 1"""
ALERT_INSERT_SQL = """INSERT INTO alert_events(rule_id, target, status, message, triggered_at, last_updated_at)
VALUES (?, ?, 'active', ?, ?, ?)"""
ALERT_TOUCH_SQL = "UPDATE alert_events SET last_updated_at = ? WHERE id = ?"
ALERT_RESOLVE_SQL = """UPDATE alert_events SET status='resolved', resolved_at=?, last_updated_at=? WHERE id=?"""

RETENTION_DELETE_SQL = """DELETE FROM {table} WHERE {key} IN (
SELECT {key} FROM {table} WHERE {condition}{column} < ? LIMIT ?
)"""
ROLLUP_INSERT_SQL = """INSERT INTO metric_rollups(category, source_id, metric_name, unit, bucket_start,
min_value, avg_value, max_value, sample_count)
SELECT ?, {source}, metric_name, unit, strftime('%Y-%m-%dT%H:00:00Z', recorded_at),
MIN(metric_value), AVG(metric_value), MAX(metric_value), COUNT(*)
FROM {table} WHERE recorded_at >= ? AND recorded_at < ?
GROUP BY {source}, metric_name, unit, strftime('%Y-%m-%dT%H:00:00Z', recorded_at)
ON CONFLICT(category, source_id, metric_name, bucket_start) DO UPDATE SET
min_value=excluded.min_value, avg_value=excluded.avg_value,
max_value=excluded.max_value, sample_count=excluded.sample_count"""

TEST_SCHEMA_TABLES_SQL = "SELECT name FROM sqlite_master WHERE type='table'"
TEST_FAILED_MIGRATION_LOOKUP_SQL = "SELECT 1 FROM schema_migrations WHERE version = ?"
TEST_BROKEN_TABLE_LOOKUP_SQL = "SELECT 1 FROM sqlite_master WHERE name = 'broken'"
TEST_BAD_MIGRATION_SQL = "CREATE TABLE broken (id INTEGER); INVALID SQL;"
TEST_METRIC_INSERT_SQL = """INSERT INTO metric_samples(metric_name, metric_value, unit, recorded_at)
VALUES ('x', 1, 'count', ?)"""
TEST_METRIC_COUNT_SQL = "SELECT COUNT(*) FROM metric_samples"
TEST_METRIC_ROLLUP_INSERT_SQL = """INSERT INTO metric_samples(metric_name, metric_value, unit, source_id, recorded_at)
VALUES ('cpu.usage_percent', ?, 'percent', 'cpu', ?)"""
TEST_METRIC_ROLLUP_RESULT_SQL = """SELECT avg_value, min_value, max_value, sample_count
FROM metric_rollups WHERE metric_name='cpu.usage_percent'"""
TEST_ALERT_RULE_INSERT_SQL = """INSERT INTO alert_rules(name, metric_name, operator, threshold, duration_seconds,
severity, enabled, created_at, updated_at, target)
VALUES ('CPU high', 'cpu.usage_percent', '>', 90, 10, 'warning', 1, ?, ?, 'cpu')"""
TEST_ALERT_COUNT_SQL = "SELECT COUNT(*) FROM alert_events"
TEST_ALERT_STATUS_SQL = "SELECT status FROM alert_events"
TEST_METRIC_ALERT_INSERT_SQL = """INSERT INTO metric_samples(metric_name, metric_value, unit, source_id, recorded_at)
VALUES ('cpu.usage_percent', 50, 'percent', 'cpu', ?)"""

__all__ = [name for name in globals() if name.endswith("_SQL")]
