import asyncio
import logging
import os
import time
from datetime import datetime, timezone

from app.collectors import cpu, disk, docker, memory, network, processes, sensors, system
from app.database.connection import connection
from app.database.queries import (
    COLLECTOR_EVENT_INSERT_SQL,
    CONTAINER_CHANGE_EVENT_INSERT_SQL,
    CONTAINER_SAMPLES_INSERT_SQL,
    DISK_SAMPLES_INSERT_SQL,
    NETWORK_SAMPLES_INSERT_SQL,
    SERVICE_CHECK_INSERT_SQL,
    SERVICE_STATE_CHANGE_EVENT_INSERT_SQL,
    SERVICES_DUE_SQL,
)
from app.services.health_checks import check_service
from app.services.alerting import evaluate as evaluate_alerts
from app.services.metrics import save_metrics, timestamp
from app.services.retention import run_retention

log = logging.getLogger("ctug.collectors")
freshness: dict[str, dict] = {}
latest_processes: list[dict] = []
latest_system: dict = {}
latest_containers: list[dict] = []
latest_disk: list[dict] = []
latest_network: list[dict] = []
latest_sensors: list[dict] = []
network_rates = network.NetworkRates()
cpu_previous: dict[str, list[int]] = {}
docker_previous: dict[str, dict] = {}
process_previous: dict[int, int] = {}
process_sample_time: float | None = None


def _metric(name: str, value: float | int, unit: str, source_id: str | None = None) -> dict:
    return {"name": name, "value": value, "unit": unit, "source_id": source_id}


def _host_proc(subpath: str) -> str:
    return os.path.join(os.getenv("HOST_PROC_PATH", "/proc"), subpath)


def collect_cpu() -> None:
    global cpu_previous
    current = cpu.read_counters(_host_proc("stat"))
    rows = []
    for core, counters in current.items():
        calculated = cpu.calculate_usage(cpu_previous.get(core), counters)
        cpu_previous[core] = counters
        if calculated:
            rows.extend(_metric(f"cpu.{name}", value, "percent", core) for name, value in calculated.items())
    cpu_previous = {core: value for core, value in cpu_previous.items() if core in current}
    try:
        with open(_host_proc("loadavg")) as f:
            parts = f.read().split()
        load1, load5, load15 = float(parts[0]), float(parts[1]), float(parts[2])
        rows.extend([_metric("load.1m", load1, "load"), _metric("load.5m", load5, "load"), _metric("load.15m", load15, "load")])
    except (OSError, ValueError, IndexError):
        try:
            load1, load5, load15 = os.getloadavg()
            rows.extend([_metric("load.1m", load1, "load"), _metric("load.5m", load5, "load"), _metric("load.15m", load15, "load")])
        except (OSError, AttributeError):
            pass
    save_metrics(rows)


def collect_memory() -> None:
    values = memory.collect(_host_proc("meminfo"))
    save_metrics(_metric(f"memory.{name}", value, "percent" if name.endswith("percent") else "bytes") for name, value in values.items())


def collect_network() -> None:
    global latest_network
    net_dev = _host_proc("1/net/dev") if os.path.exists(_host_proc("1/net/dev")) else _host_proc("net/dev")
    data = network_rates.update(network.collect(net_dev), time.monotonic())
    at = timestamp()
    latest_network = [
        {"interface": interface, "metric_name": name, "metric_value": value}
        for interface, values in data.items() for name, value in values.items()
    ]
    with connection() as db:
        db.executemany(
            NETWORK_SAMPLES_INSERT_SQL,
            [
                (interface, name, value, "bytes_per_second" if name.endswith("per_second") else "count", at)
                for interface, values in data.items() for name, value in values.items() if value is not None
            ],
        )


def collect_disk() -> None:
    global latest_disk
    filesystems, devices = disk.collect(
        os.getenv("HOST_PROC_PATH", "/proc"),
        os.getenv("HOST_ROOT_PATH", "/"),
    )
    at = timestamp()
    latest_disk = [
        {"device": entry["device"], "mount_point": entry["mount_point"], "metric_name": name, "metric_value": value}
        for entry in filesystems for name, value in entry.items()
        if name in {"total_bytes", "used_bytes", "available_bytes", "usage_percent"}
    ] + [
        {"device": entry["device"], "mount_point": None, "metric_name": name, "metric_value": value}
        for entry in devices for name, value in entry.items() if name != "device"
    ]
    with connection() as db:
        db.executemany(
            DISK_SAMPLES_INSERT_SQL,
            [
                (entry["device"], entry["mount_point"], name, value, "percent" if name.endswith("percent") else "bytes", at)
                for entry in filesystems for name, value in entry.items() if name in {"total_bytes", "used_bytes", "available_bytes", "usage_percent"}
            ] + [
                (entry["device"], None, name, value, "bytes" if name.endswith("bytes") else "operations", at)
                for entry in devices for name, value in entry.items() if name != "device"
            ],
        )


def collect_processes() -> None:
    global latest_processes, process_previous, process_sample_time
    passwd_path = os.path.join(os.getenv("HOST_ROOT_PATH", "/"), "etc", "passwd")
    current = processes.collect(os.getenv("HOST_PROC_PATH", "/proc"), passwd_path=passwd_path)
    now = time.monotonic()
    elapsed = now - process_sample_time if process_sample_time is not None else 0
    ticks_per_second = os.sysconf("SC_CLK_TCK")
    for item in current:
        ticks = item["cpu_ticks"]
        item["cpu_percent"] = processes.cpu_percent(process_previous.get(item["pid"]), ticks, elapsed, ticks_per_second)
        process_previous[item["pid"]] = ticks
        item.pop("cpu_ticks")
    process_previous = {item["pid"]: process_previous[item["pid"]] for item in current}
    process_sample_time = now
    latest_processes = current


def collect_system() -> None:
    global latest_system
    details = system.collect(os.getenv("HOST_PROC_PATH", "/proc"), os.getenv("HOST_ROOT_PATH", "/"))
    latest_system = details
    save_metrics([
        _metric("system.uptime_seconds", details["uptime_seconds"], "seconds"),
        _metric("system.cpu_count", details["cpu_count"], "count"),
    ])


def collect_sensors() -> None:
    global latest_sensors
    sys_root = os.getenv("HOST_SYS_PATH") or ("/host/sys" if os.path.isdir("/host/sys") else "/sys")
    readings = sensors.collect(sys_root)
    latest_sensors = readings
    save_metrics([
        _metric("temperature.celsius", item["celsius"], "celsius", item["source_id"])
        for item in readings
    ])


def collect_docker() -> None:
    global latest_containers, docker_previous
    previous = {container["id"]: container for container in latest_containers}
    current = docker.collect(previous_stats=docker_previous)
    changes = []
    for container in current:
        old = previous.get(container["id"])
        if old is None or old["state"] != container["state"] or old.get("health") != container.get("health"):
            changes.append(
                (container, f'{container["name"]} is {container["state"]}' + (f' ({container["health"]})' if container.get("health") else ""))
            )
    current_ids = {container["id"] for container in current}
    for container_id, old in previous.items():
        if container_id not in current_ids:
            changes.append((old, f'{old["name"]} was removed'))
    latest_containers = current
    docker_previous = {
        container["id"]: container["raw_stats"]
        for container in latest_containers if "raw_stats" in container
    }
    at = timestamp()
    with connection() as db:
        db.executemany(
            CONTAINER_SAMPLES_INSERT_SQL,
            [
                (container["id"], container["name"], name, value, unit, at)
                for container in latest_containers
                for name, value, unit in [
                    (name, value, "percent" if name == "cpu_percent" else "bytes")
                    for name, value in container.get("metrics", {}).items()
                ]
                if value is not None
            ],
        )
        db.executemany(
            CONTAINER_CHANGE_EVENT_INSERT_SQL,
            [
                (
                    "warning" if container["state"] != "running" or container.get("health") == "unhealthy" else "info",
                    message, container["id"], at,
                )
                for container, message in changes
            ],
        )


def collect_services() -> None:
    now = datetime.now(timezone.utc)
    with connection() as db:
        services = db.execute(SERVICES_DUE_SQL).fetchall()
    for service in services:
        if service["last_checked"]:
            last = datetime.fromisoformat(service["last_checked"].replace("Z", "+00:00"))
            if (now - last).total_seconds() < service["interval_seconds"]:
                continue
        result = check_service(
            service["url"], min(service["timeout_seconds"], 10),
            service["expected_status"], service["expected_body"],
        )
        with connection() as db:
            db.execute(
                SERVICE_CHECK_INSERT_SQL,
                (service["id"], result["status"], result["status_code"], result["response_time_ms"], result["error_message"], timestamp()),
            )
            if service["last_status"] and service["last_status"] != result["status"]:
                db.execute(
                    SERVICE_STATE_CHANGE_EVENT_INSERT_SQL,
                    (
                        "error" if result["status"] == "down" else "info",
                        f"Service {service['name']} is {result['status']}",
                        str(service["id"]), timestamp(),
                    ),
                )


async def _loop(name: str, interval: int, collector) -> None:
    while True:
        started = time.monotonic()
        previous_error = freshness.get(name, {}).get("error")
        try:
            await asyncio.to_thread(collector)
            freshness[name] = {"last_success": datetime.now(timezone.utc).isoformat(), "error": None}
            if previous_error is not None:
                with connection() as db:
                    db.execute(
                        COLLECTOR_EVENT_INSERT_SQL,
                        ("collector_recovered", "info", f"Collector {name} recovered", name, timestamp()),
                    )
        except Exception as exc:
            log.exception("Collector %s failed", name)
            freshness[name] = {"last_success": freshness.get(name, {}).get("last_success"), "error": str(exc)}
            if previous_error != str(exc):
                try:
                    with connection() as db:
                        db.execute(
                            COLLECTOR_EVENT_INSERT_SQL,
                            ("collector_error", "error", f"Collector {name} failed", name, timestamp()),
                        )
                except Exception:
                    log.exception("Failed to record collector error")
        await asyncio.sleep(max(0, interval - (time.monotonic() - started)))


async def run_scheduler() -> None:
    def interval(key: str, default: int) -> int:
        try:
            value = int(os.getenv(f"{key}_INTERVAL_SECONDS", str(default)))
            if 1 <= value <= 86400:
                return value
        except ValueError:
            pass
        log.warning("Invalid interval for %s; using %s seconds", key, default)
        return default

    jobs = [
        ("cpu", interval("CPU", 5), collect_cpu), ("memory", interval("MEMORY", 5), collect_memory),
        ("network", interval("NETWORK", 5), collect_network), ("disk", interval("DISK", 30), collect_disk),
        ("processes", interval("PROCESSES", 15), collect_processes), ("system", interval("SYSTEM", 300), collect_system),
        ("sensors", interval("SENSORS", 15), collect_sensors),
        ("retention", interval("RETENTION", 3600), run_retention),
        ("services", interval("SERVICES", 5), collect_services), ("alerts", interval("ALERTS", 5), evaluate_alerts),
    ]
    if os.getenv("DOCKER_API_URL"):
        jobs.append(("docker", interval("DOCKER", 10), collect_docker))
    tasks = [asyncio.create_task(_loop(*job), name=f"collector-{job[0]}") for job in jobs]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
