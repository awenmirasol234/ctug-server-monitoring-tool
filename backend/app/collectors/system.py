import os
import platform
import socket
import time
from pathlib import Path


def collect(proc_root: str | Path = "/proc", host_root: str | Path = "/") -> dict:
    root = Path(proc_root)
    uptime = float((root / "uptime").read_text().split()[0])
    hostname_path = root / "sys/kernel/hostname"
    try:
        hostname = hostname_path.read_text().strip()
    except OSError:
        hostname = socket.gethostname()
    os_release = {}
    try:
        for line in (Path(host_root) / "etc/os-release").read_text().splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                os_release[key] = value.strip('"')
    except OSError:
        pass
    return {
        "hostname": hostname,
        "os": os_release.get("PRETTY_NAME", platform.platform()),
        "kernel": platform.release(),
        "architecture": platform.machine(),
        "cpu_count": os.cpu_count() or 0,
        "uptime_seconds": uptime,
        "boot_time": time.time() - uptime,
    }
