import os
from datetime import datetime, timedelta, timezone

from app.database.connection import connection


def _retention_days(key: str, default: int) -> int:
    return max(1, int(os.getenv(key, str(default))))


def run_retention(batch_size: int = 1000) -> int:
    now = datetime.now(timezone.utc)
    raw_days = _retention_days("RAW_RETENTION_DAYS", 14)
    rollup_start = (now - timedelta(days=_retention_days("ROLLUP_RETENTION_DAYS", 90))).isoformat().replace("+00:00", "Z")
    raw_cutoff = (now - timedelta(days=raw_days)).isoformat().replace("+00:00", "Z")
    _rollup("host", "COALESCE(source_id, '')", "metric_samples", rollup_start, raw_cutoff)
    _rollup("disk", "device || '|' || COALESCE(mount_point, '')", "disk_samples", rollup_start, raw_cutoff)
    _rollup("network", "interface", "network_samples", rollup_start, raw_cutoff)
    _rollup("container", "container_id || '|' || container_name", "container_samples", rollup_start, raw_cutoff)
    policies = [
        ("metric_samples", "recorded_at", raw_days, ""),
        ("disk_samples", "recorded_at", raw_days, ""),
        ("network_samples", "recorded_at", raw_days, ""),
        ("container_samples", "recorded_at", raw_days, ""),
        ("service_checks", "checked_at", _retention_days("SERVICE_RETENTION_DAYS", 30), ""),
        ("alert_events", "triggered_at", _retention_days("ALERT_RETENTION_DAYS", 180), "status = 'resolved' AND "),
        ("system_events", "recorded_at", _retention_days("EVENT_RETENTION_DAYS", 90), ""),
        ("metric_rollups", "bucket_start", _retention_days("ROLLUP_RETENTION_DAYS", 90), ""),
    ]
    removed = 0
    for table, column, days, condition in policies:
        cutoff = (now - timedelta(days=days)).isoformat().replace("+00:00", "Z")
        key = "rowid" if table == "metric_rollups" else "id"
        while True:
            with connection() as db:
                cursor = db.execute(
                    f"DELETE FROM {table} WHERE {key} IN (SELECT {key} FROM {table} WHERE {condition}{column} < ? LIMIT ?)",
                    (cutoff, batch_size),
                )
                count = cursor.rowcount
            removed += count
            if count < batch_size:
                break
    return removed


def _rollup(category: str, source: str, table: str, start: str, end: str) -> None:
    with connection() as db:
        db.execute(
            f"""INSERT INTO metric_rollups(category, source_id, metric_name, unit, bucket_start,
                   min_value, avg_value, max_value, sample_count)
               SELECT ?, {source}, metric_name, unit, strftime('%Y-%m-%dT%H:00:00Z', recorded_at),
                      MIN(metric_value), AVG(metric_value), MAX(metric_value), COUNT(*)
               FROM {table} WHERE recorded_at >= ? AND recorded_at < ?
               GROUP BY {source}, metric_name, unit, strftime('%Y-%m-%dT%H:00:00Z', recorded_at)
               ON CONFLICT(category, source_id, metric_name, bucket_start) DO UPDATE SET
                 min_value=excluded.min_value, avg_value=excluded.avg_value,
                 max_value=excluded.max_value, sample_count=excluded.sample_count""",
            (category, start, end),
        )
