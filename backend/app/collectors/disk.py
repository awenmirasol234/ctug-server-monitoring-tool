from pathlib import Path
import os

PSEUDO_FILESYSTEMS = {
    "proc", "sysfs", "tmpfs", "devtmpfs", "devpts", "cgroup", "cgroup2",
    "securityfs", "debugfs", "tracefs", "pstore", "configfs", "mqueue",
    "hugetlbfs", "fusectl", "rpc_pipefs", "autofs", "squashfs", "overlay",
    "nsfs", "ramfs",
}


def parse_mounts(text: str) -> list[tuple[str, str, str]]:
    mounts = []
    for line in text.splitlines():
        try:
            left, right = line.split(" - ", 1)
            fields, tail = left.split(), right.split()
            mount_point = fields[4]
            for escaped, char in (("\\040", " "), ("\\011", "\t"), ("\\134", "\\")):
                mount_point = mount_point.replace(escaped, char)
            fs_type, device = tail[0], tail[1]
            if fs_type not in PSEUDO_FILESYSTEMS:
                mounts.append((device, mount_point, fs_type))
        except (ValueError, IndexError):
            continue
    return mounts


def filesystem_samples(mounts: list[tuple[str, str, str]], root: str | Path = "/host/root") -> list[dict]:
    samples = []
    seen_devices = set()
    for device, mount_point, fs_type in mounts:
        if device in seen_devices:
            continue
        seen_devices.add(device)
        path = Path(root) / mount_point.lstrip("/")
        try:
            stats = os.statvfs(path)
        except OSError:
            continue
        total = stats.f_blocks * stats.f_frsize
        available = stats.f_bavail * stats.f_frsize
        used = total - stats.f_bfree * stats.f_frsize
        samples.append({
            "device": device, "mount_point": mount_point, "filesystem": fs_type,
            "total_bytes": total, "used_bytes": used, "available_bytes": available,
            "usage_percent": used * 100 / total if total else 0,
        })
    return samples


def parse_diskstats(text: str) -> list[dict]:
    result = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 14:
            continue
        try:
            sectors_read, reads = int(fields[5]), int(fields[3])
            sectors_written, writes = int(fields[9]), int(fields[7])
        except ValueError:
            continue
        result.append({
            "device": fields[2],
            "read_bytes": sectors_read * 512,
            "write_bytes": sectors_written * 512,
            "read_operations": reads,
            "write_operations": writes,
        })
    return result


def collect(proc_root: str = "/host/proc", host_root: str = "/host/root") -> tuple[list[dict], list[dict]]:
    root = Path(proc_root)
    mounts = parse_mounts((root / "1/mountinfo").read_text())
    filesystems = filesystem_samples(mounts, host_root)
    io = parse_diskstats((root / "diskstats").read_text())
    return filesystems, io
