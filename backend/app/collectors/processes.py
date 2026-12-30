import os
import time
from pathlib import Path

try:
    import pwd
except ImportError:
    pwd = None


def cpu_percent(previous_ticks: int | None, current_ticks: int, elapsed: float, ticks_per_second: int) -> float | None:
    if previous_ticks is None or elapsed <= 0 or current_ticks < previous_ticks or ticks_per_second <= 0:
        return None
    return (current_ticks - previous_ticks) * 100 / ticks_per_second / elapsed


def collect(proc_root: str = "/host/proc", limit: int = 100, passwd_path: str = "/etc/passwd") -> list[dict]:
    root = Path(proc_root)
    page_size = os.sysconf("SC_PAGE_SIZE")
    users = {}
    try:
        for line in Path(passwd_path).read_text().splitlines():
            fields = line.split(":")
            if len(fields) > 2:
                users[int(fields[2])] = fields[0]
    except (OSError, ValueError):
        pass
    processes = []
    for path in root.iterdir():
        if not path.name.isdigit():
            continue
        try:
            fields = (path / "stat").read_text().rsplit(")", 1)
            name = fields[0].split("(", 1)[1]
            stat = fields[1].split()
            rss_bytes = max(0, int(stat[21])) * page_size
            uid = int(next(line for line in (path / "status").read_text().splitlines() if line.startswith("Uid:")).split()[1])
            user = users.get(uid)
            if user is None:
                try:
                    user = pwd.getpwuid(uid).pw_name if pwd else str(uid)
                except KeyError:
                    user = str(uid)
            processes.append({
                "pid": int(path.name), "name": name, "user": user,
                "resident_bytes": rss_bytes, "cpu_ticks": int(stat[11]) + int(stat[12]),
            })
        except (OSError, ValueError, IndexError, StopIteration):
            continue
    return sorted(processes, key=lambda process: process["resident_bytes"], reverse=True)[:limit]
