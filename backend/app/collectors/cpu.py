from pathlib import Path


def read_counters(path: str | Path = "/proc/stat") -> dict[str, list[int]]:
    counters = {}
    for line in Path(path).read_text().splitlines():
        fields = line.split()
        if not fields or fields[0] != "cpu" and not fields[0].startswith("cpu"):
            continue
        try:
            counters[fields[0]] = [int(value) for value in fields[1:9]]
        except ValueError:
            continue
    return counters


def calculate_usage(previous: list[int] | None, current: list[int]) -> dict[str, float] | None:
    if previous is None or len(previous) != len(current):
        return None
    old = previous + [0] * max(0, len(current) - len(previous))
    new = current
    delta = [after - before for before, after in zip(old, new)]
    total = sum(delta)
    if total <= 0 or any(value < 0 for value in delta):
        return None
    idle = delta[3] + (delta[4] if len(delta) > 4 else 0)
    return {
        "usage_percent": (total - idle) * 100 / total,
        "user_percent": delta[0] * 100 / total,
        "nice_percent": (delta[1] if len(delta) > 1 else 0) * 100 / total,
        "system_percent": (delta[2] if len(delta) > 2 else 0) * 100 / total,
        "idle_percent": idle * 100 / total,
        "iowait_percent": (delta[4] if len(delta) > 4 else 0) * 100 / total,
        "irq_percent": (delta[5] if len(delta) > 5 else 0) * 100 / total,
        "softirq_percent": (delta[6] if len(delta) > 6 else 0) * 100 / total,
        "steal_percent": (delta[7] if len(delta) > 7 else 0) * 100 / total,
    }
