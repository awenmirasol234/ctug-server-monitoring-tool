import json
import os
from urllib.parse import quote
from urllib.request import urlopen


def cpu_percent(current: dict, previous: dict | None) -> float | None:
    if previous is None:
        return None
    try:
        cpu_delta = current["cpu_stats"]["cpu_usage"]["total_usage"] - previous["cpu_stats"]["cpu_usage"]["total_usage"]
        system_delta = current["cpu_stats"]["system_cpu_usage"] - previous["cpu_stats"]["system_cpu_usage"]
        online = current["cpu_stats"].get("online_cpus") or len(current["cpu_stats"]["cpu_usage"].get("percpu_usage", [])) or 1
        if cpu_delta < 0 or system_delta <= 0:
            return None
        return cpu_delta / system_delta * online * 100
    except (KeyError, TypeError, ZeroDivisionError):
        return None


def parse_stats(current: dict, previous: dict | None = None) -> dict:
    result = {"cpu_percent": cpu_percent(current, previous)}
    memory = current.get("memory_stats", {})
    usage = memory.get("usage")
    cache = memory.get("stats", {}).get("inactive_file", memory.get("stats", {}).get("cache", 0))
    result["memory_bytes"] = max(0, usage - cache) if isinstance(usage, int) else None
    result["memory_limit_bytes"] = memory.get("limit")
    rx = tx = 0
    for counters in current.get("networks", {}).values():
        rx += counters.get("rx_bytes", 0)
        tx += counters.get("tx_bytes", 0)
    result["network_rx_bytes"] = rx if current.get("networks") else None
    result["network_tx_bytes"] = tx if current.get("networks") else None
    read = written = 0
    for entry in current.get("blkio_stats", {}).get("io_service_bytes_recursive", []) or []:
        if entry.get("op") == "Read":
            read += entry.get("value", 0)
        elif entry.get("op") == "Write":
            written += entry.get("value", 0)
    result["block_read_bytes"] = read
    result["block_write_bytes"] = written
    return result


def _get(base: str, path: str) -> dict | list:
    with urlopen(base + path, timeout=3) as response:
        return json.load(response)


def collect(endpoint: str | None = None, previous_stats: dict[str, dict] | None = None) -> list[dict]:
    base = (endpoint or os.getenv("DOCKER_API_URL", "")).rstrip("/")
    if not base:
        return []
    containers = _get(base, "/v1.45/containers/json?all=1")
    if not isinstance(containers, list):
        return []
    previous_stats = previous_stats or {}
    result = []
    for item in containers[:100]:
        if not isinstance(item, dict):
            continue
        container_id = item.get("Id")
        if not container_id:
            continue
        try:
            detail = _get(base, f"/v1.45/containers/{quote(container_id, safe='')}/json")
        except (OSError, ValueError):
            continue
        state = detail.get("State", {})
        entry = {
            "id": container_id,
            "name": (item.get("Names") or [container_id[:12]])[0].lstrip("/"),
            "image": item.get("Image", ""),
            "state": state.get("Status", item.get("State", "unknown")),
            "status": item.get("Status", ""),
            "health": state.get("Health", {}).get("Status"),
            "created_at": item.get("Created"),
            "started_at": state.get("StartedAt"),
            "restart_count": detail.get("RestartCount"),
            "metrics": {},
        }
        if entry["state"] == "running":
            try:
                stats = _get(base, f"/v1.45/containers/{quote(container_id, safe='')}/stats?stream=false")
                entry["metrics"] = parse_stats(stats, previous_stats.get(container_id))
                entry["raw_stats"] = stats
            except (OSError, ValueError):
                entry["metrics"] = {}
        result.append(entry)
    return result
