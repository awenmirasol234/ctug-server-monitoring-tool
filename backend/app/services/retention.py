import os
from datetime import datetime, timedelta, timezone

from app.database.connection import connection
from app.database.queries import RETENTION_DELETE_SQL, ROLLUP_INSERT_SQL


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
                    RETENTION_DELETE_SQL.format(table=table, key=key, condition=condition, column=column),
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
            ROLLUP_INSERT_SQL.format(source=source, table=table),
            (category, start, end),
        )
