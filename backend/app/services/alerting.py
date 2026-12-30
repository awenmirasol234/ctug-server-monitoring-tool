from datetime import datetime, timezone

from app.database.connection import connection
from app.database.queries import (
    ALERT_ACTIVE_TARGET_SQL,
    ALERT_INSERT_SQL,
    ALERTS_RESOLVE_RULE_SQL,
    ALERT_RESOLVE_SQL,
    ALERT_RULES_ALL_SQL,
    ALERT_TOUCH_SQL,
    SERVICE_ALERT_TARGETS_SQL,
)
from app.services.metrics import latest_metrics, latest_table

pending_since: dict[tuple[int, str], datetime] = {}
OPERATORS = {">", ">=", "<", "<=", "unavailable", "stopped", "unhealthy"}


def _condition(value, operator: str, threshold) -> bool:
    if operator == ">":
        return value > threshold
    if operator == ">=":
        return value >= threshold
    if operator == "<":
        return value < threshold
    if operator == "<=":
        return value <= threshold
    return False


def _targets(rule: dict) -> list[tuple[str, object]]:
    metric_name = rule["metric_name"]
    target = rule.get("target")
    if metric_name == "service.unavailable":
        with connection() as db:
            rows = db.execute(SERVICE_ALERT_TARGETS_SQL)
            return [(str(row["id"]), row["status"] != "up") for row in rows if target is None or str(row["id"]) == target]
    if metric_name == "container.state":
        from app.services.scheduler import latest_containers
        return [(item["id"], item) for item in latest_containers if target is None or item["id"] == target]
    if metric_name.startswith("disk."):
        return [
            (f'{item.get("device")}:{item.get("mount_point")}', item["metric_value"])
            for item in latest_table("disk_samples")
            if item["metric_name"] == metric_name.removeprefix("disk.")
            and (target is None or f'{item.get("device")}:{item.get("mount_point")}' == target)
        ]
    if metric_name == "cpu.usage_percent" and target is None:
        target = "cpu"
    return [
        (str(item.get("source_id") or ""), item["metric_value"])
        for item in latest_metrics([metric_name])
        if target is None or str(item.get("source_id") or "") == target
    ]


def evaluate(now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    with connection() as db:
        rules = [dict(row) for row in db.execute(ALERT_RULES_ALL_SQL)]
    for rule in rules:
        if rule["operator"] not in OPERATORS:
            continue
        if not rule["enabled"]:
            with connection() as db:
                db.execute(
                    ALERTS_RESOLVE_RULE_SQL,
                    (now.isoformat(), now.isoformat(), rule["id"]),
                )
            for key in [key for key in pending_since if key[0] == rule["id"]]:
                pending_since.pop(key, None)
            continue
        for target, value in _targets(rule):
            if rule["metric_name"] == "service.unavailable":
                breached = bool(value)
            elif rule["metric_name"] == "container.state":
                breached = value["state"] != "running" if rule["operator"] == "stopped" else value.get("health") == "unhealthy"
            elif isinstance(value, (int, float)):
                breached = _condition(value, rule["operator"], rule["threshold"])
            else:
                continue
            key = (rule["id"], target)
            with connection() as db:
                active = db.execute(ALERT_ACTIVE_TARGET_SQL, key).fetchone()
                if breached and active is None:
                    started = pending_since.setdefault(key, now)
                    if (now - started).total_seconds() >= rule["duration_seconds"]:
                        db.execute(
                            ALERT_INSERT_SQL,
                            (rule["id"], target, f'{rule["name"]} condition met for {target or "host"}', now.isoformat(), now.isoformat()),
                        )
                        pending_since.pop(key, None)
                elif breached and active:
                    db.execute(ALERT_TOUCH_SQL, (now.isoformat(), active["id"]))
                elif not breached:
                    pending_since.pop(key, None)
                    if active:
                        db.execute(ALERT_RESOLVE_SQL, (now.isoformat(), now.isoformat(), active["id"]))
