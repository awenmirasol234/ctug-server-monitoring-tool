import os
from datetime import datetime, timedelta, timezone
from typing import Iterable

from app.database.connection import connection
from app.database.queries import (
    CONTAINER_HISTORY_SQL,
    METRIC_COUNT_SINCE_SQL,
    METRIC_HISTORY_DOWNSAMPLED_SQL,
    METRIC_HISTORY_RAW_SQL,
    METRIC_INSERT_SQL,
    METRIC_LATEST_ALL_SQL,
    METRIC_LATEST_FILTERED_SQL,
    METRIC_ROLLUP_HISTORY_SQL,
    TABLE_HISTORY_COUNT_SQL,
    TABLE_HISTORY_DOWNSAMPLED_SQL,
    TABLE_HISTORY_RAW_SQL,
    TABLE_LATEST_SQL,
)


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def save_metrics(metrics: Iterable[dict]) -> None:
    rows = [(m["name"], m["value"], m["unit"], m.get("source_id"), m.get("recorded_at", timestamp())) for m in metrics]
    if not rows:
        return
    with connection() as db:
        db.executemany(METRIC_INSERT_SQL, rows)


def latest_metrics(names: list[str] | None = None) -> list[dict]:
    with connection() as db:
        if names:
            marks = ",".join("?" for _ in names)
            rows = db.execute(METRIC_LATEST_FILTERED_SQL.format(marks=marks), names)
        else:
            rows = db.execute(METRIC_LATEST_ALL_SQL)
        return [dict(row) for row in rows]


def history(name: str, since: str, limit: int = 2000) -> list[dict]:
    now = datetime.now(timezone.utc)
    raw_days = max(1, int(os.getenv("RAW_RETENTION_DAYS", "14")))
    raw_cutoff = now - timedelta(days=raw_days)
    since_time = datetime.fromisoformat(since.replace("Z", "+00:00"))
    rollups = []
    if since_time < raw_cutoff:
        rollup_limit = max(1, limit // 2)
        bucket = max(3600, int((raw_cutoff.timestamp() - since_time.timestamp()) // rollup_limit))
        with connection() as db:
            rows = db.execute(
                METRIC_ROLLUP_HISTORY_SQL,
                (name, raw_cutoff.isoformat().replace("+00:00", "Z"), since, bucket),
            )
            rollups = [dict(row) for row in rows]
    raw_since = max(since_time, raw_cutoff).isoformat().replace("+00:00", "Z")
    raw_limit = max(1, limit - len(rollups))
    with connection() as db:
        count = db.execute(METRIC_COUNT_SINCE_SQL, (name, raw_since)).fetchone()[0]
        if count <= raw_limit:
            rows = db.execute(METRIC_HISTORY_RAW_SQL, (name, raw_since))
        else:
            start = max(since_time, raw_cutoff).timestamp()
            bucket = max(1, int((now.timestamp() - start) // raw_limit))
            rows = db.execute(METRIC_HISTORY_DOWNSAMPLED_SQL, (name, raw_since, bucket))
        return sorted(rollups + [dict(row) for row in rows], key=lambda row: row["recorded_at"])


def table_history(table: str, metric_name: str, since: str, limit: int = 2000) -> list[dict]:
    if table == "disk_samples":
        keys = "device, mount_point"
    elif table == "network_samples":
        keys = "interface"
    else:
        raise ValueError("Unsupported metric table")
    with connection() as db:
        count = db.execute(
            TABLE_HISTORY_COUNT_SQL.format(table=table),
            (metric_name, since),
        ).fetchone()[0]
        if count <= limit:
            rows = db.execute(
                TABLE_HISTORY_RAW_SQL.format(table=table),
                (metric_name, since),
            )
        else:
            start = datetime.fromisoformat(since.replace("Z", "+00:00")).timestamp()
            bucket = max(1, int((datetime.now(timezone.utc).timestamp() - start) // limit))
            rows = db.execute(
                TABLE_HISTORY_DOWNSAMPLED_SQL.format(table=table, keys=keys),
                (metric_name, since, bucket, limit),
            )
        return [dict(row) for row in rows]


def latest_table(table: str) -> list[dict]:
    if table == "disk_samples":
        keys = "device, mount_point, metric_name"
    elif table == "network_samples":
        keys = "interface, metric_name"
    else:
        raise ValueError("Unsupported metric table")
    with connection() as db:
        rows = db.execute(TABLE_LATEST_SQL.format(table=table, keys=keys))
        return [dict(row) for row in rows]


def container_history(container_id: str, limit: int = 500) -> list[dict]:
    with connection() as db:
        rows = db.execute(CONTAINER_HISTORY_SQL, (container_id, limit))
        return list(reversed([dict(row) for row in rows]))
