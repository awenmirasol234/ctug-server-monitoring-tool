import os
from datetime import datetime, timedelta, timezone
from typing import Iterable

from app.database.connection import connection


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def save_metrics(metrics: Iterable[dict]) -> None:
    rows = [(m["name"], m["value"], m["unit"], m.get("source_id"), m.get("recorded_at", timestamp())) for m in metrics]
    if not rows:
        return
    with connection() as db:
        db.executemany(
            "INSERT INTO metric_samples(metric_name, metric_value, unit, source_id, recorded_at) VALUES (?, ?, ?, ?, ?)",
            rows,
        )


def latest_metrics(names: list[str] | None = None) -> list[dict]:
    with connection() as db:
        if names:
            marks = ",".join("?" for _ in names)
            rows = db.execute(
                f"""SELECT m.metric_name, m.metric_value, m.unit, m.source_id, m.recorded_at
                    FROM metric_samples m JOIN (
                        SELECT metric_name, source_id, MAX(id) AS id FROM metric_samples
                        WHERE metric_name IN ({marks}) GROUP BY metric_name, source_id
                    ) latest ON latest.id = m.id ORDER BY m.metric_name""",
                names,
            )
        else:
            rows = db.execute(
                """SELECT m.metric_name, m.metric_value, m.unit, m.source_id, m.recorded_at
                   FROM metric_samples m JOIN (
                       SELECT metric_name, source_id, MAX(id) AS id FROM metric_samples
                       GROUP BY metric_name, source_id
                   ) latest ON latest.id = m.id ORDER BY m.metric_name"""
            )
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
                """SELECT metric_name, SUM(avg_value * sample_count) / SUM(sample_count) AS metric_value,
                          unit, NULLIF(source_id, '') AS source_id, MIN(bucket_start) AS recorded_at,
                          MIN(min_value) AS min_value, MAX(max_value) AS max_value, SUM(sample_count) AS sample_count
                   FROM metric_rollups WHERE category='host' AND metric_name=? AND bucket_start < ?
                     AND bucket_start >= ?
                   GROUP BY source_id, CAST(strftime('%s', bucket_start) AS INTEGER) / ?
                   ORDER BY recorded_at""",
                (name, raw_cutoff.isoformat().replace("+00:00", "Z"), since, bucket),
            )
            rollups = [dict(row) for row in rows]
    raw_since = max(since_time, raw_cutoff).isoformat().replace("+00:00", "Z")
    raw_limit = max(1, limit - len(rollups))
    with connection() as db:
        count = db.execute(
            "SELECT COUNT(*) FROM metric_samples WHERE metric_name = ? AND recorded_at >= ?",
            (name, raw_since),
        ).fetchone()[0]
        if count <= raw_limit:
            rows = db.execute(
                """SELECT metric_name, metric_value, unit, source_id, recorded_at FROM metric_samples
                   WHERE metric_name = ? AND recorded_at >= ? ORDER BY recorded_at""",
                (name, raw_since),
            )
        else:
            start = max(since_time, raw_cutoff).timestamp()
            bucket = max(1, int((now.timestamp() - start) // raw_limit))
            rows = db.execute(
                """SELECT metric_name, AVG(metric_value) AS metric_value, unit, source_id,
                          MIN(recorded_at) AS recorded_at, MIN(metric_value) AS min_value,
                          MAX(metric_value) AS max_value
                   FROM metric_samples WHERE metric_name = ? AND recorded_at >= ?
                   GROUP BY source_id, CAST(strftime('%s', recorded_at) AS INTEGER) / ?
                   ORDER BY recorded_at""",
                 (name, raw_since, bucket),
            )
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
            f"SELECT COUNT(*) FROM {table} WHERE metric_name=? AND recorded_at>=?",
            (metric_name, since),
        ).fetchone()[0]
        if count <= limit:
            rows = db.execute(
                f"SELECT * FROM {table} WHERE metric_name=? AND recorded_at>=? ORDER BY recorded_at",
                (metric_name, since),
            )
        else:
            start = datetime.fromisoformat(since.replace("Z", "+00:00")).timestamp()
            bucket = max(1, int((datetime.now(timezone.utc).timestamp() - start) // limit))
            rows = db.execute(
                f"""SELECT {keys}, metric_name, AVG(metric_value) AS metric_value, MIN(metric_value) AS min_value,
                           MAX(metric_value) AS max_value, unit, MIN(recorded_at) AS recorded_at
                    FROM {table} WHERE metric_name=? AND recorded_at>=?
                    GROUP BY {keys}, CAST(strftime('%s', recorded_at) AS INTEGER) / ?
                    ORDER BY recorded_at LIMIT ?""",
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
        rows = db.execute(
            f"""SELECT sample.* FROM {table} sample JOIN (
                    SELECT {keys}, MAX(id) AS id FROM {table} GROUP BY {keys}
                ) latest ON latest.id = sample.id"""
        )
        return [dict(row) for row in rows]


def container_history(container_id: str, limit: int = 500) -> list[dict]:
    with connection() as db:
        rows = db.execute(
            """SELECT metric_name, metric_value, unit, recorded_at FROM container_samples
               WHERE container_id = ? ORDER BY recorded_at DESC LIMIT ?""",
            (container_id, limit),
        )
        return list(reversed([dict(row) for row in rows]))
