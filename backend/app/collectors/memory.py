from pathlib import Path


def parse_meminfo(text: str) -> dict[str, int]:
    values = {}
    for line in text.splitlines():
        try:
            name, raw = line.split(":", 1)
            fields = raw.split()
            values[name] = int(fields[0]) * (1024 if len(fields) > 1 and fields[1] == "kB" else 1)
        except (ValueError, IndexError):
            continue
    total = values.get("MemTotal")
    available = values.get("MemAvailable")
    if total is None or available is None:
        return {}
    swap_total = values.get("SwapTotal", 0)
    swap_free = values.get("SwapFree", 0)
    return {
        "total_bytes": total,
        "available_bytes": available,
        "used_bytes": max(0, total - available),
        "cached_bytes": values.get("Cached", 0),
        "buffers_bytes": values.get("Buffers", 0),
        "swap_total_bytes": swap_total,
        "swap_available_bytes": swap_free,
        "swap_used_bytes": max(0, swap_total - swap_free),
        "usage_percent": (total - available) * 100 / total if total else 0,
    }


def collect(path: str | Path = "/proc/meminfo") -> dict[str, int]:
    return parse_meminfo(Path(path).read_text())
