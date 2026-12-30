from pathlib import Path


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text().strip()
    except OSError:
        return None


def _read_temp_c(path: Path) -> float | None:
    raw = _read_text(path)
    if raw is None:
        return None
    try:
        value = int(raw) / 1000.0
    except ValueError:
        return None
    # Ignore disconnected/bogus sensor readings outside plausible hardware bounds
    if value <= -50.0 or value >= 200.0:
        return None
    return round(value, 1)


def collect(sys_root: str | Path = "/host/sys") -> list[dict]:
    root = Path(sys_root)
    sensors: list[dict] = []
    seen: set[str] = set()

    # Prefer hwmon sensors first (more descriptive names/labels + critical thresholds)
    hwmon_dir = root / "class" / "hwmon"
    if hwmon_dir.is_dir():
        for dev in sorted(hwmon_dir.iterdir()):
            if not dev.is_dir():
                continue
            chip = _read_text(dev / "name") or dev.name
            for temp_input in sorted(dev.glob("temp*_input")):
                prefix = temp_input.name[: -len("_input")]
                celsius = _read_temp_c(temp_input)
                if celsius is None:
                    continue
                label = _read_text(dev / f"{prefix}_label") or chip
                source_id = f"{dev.name}:{prefix}"
                if source_id in seen:
                    continue
                seen.add(source_id)
                crit = _read_temp_c(dev / f"{prefix}_crit") or _read_temp_c(dev / f"{prefix}_max")
                sensors.append({
                    "source_id": source_id,
                    "label": f"{chip} ({label})" if label != chip else chip,
                    "celsius": celsius,
                    "critical_celsius": crit,
                })

    thermal_dir = root / "class" / "thermal"
    if thermal_dir.is_dir():
        for zone in sorted(thermal_dir.glob("thermal_zone*")):
            if not zone.is_dir():
                continue
            celsius = _read_temp_c(zone / "temp")
            if celsius is None:
                continue
            zone_type = _read_text(zone / "type") or zone.name
            source_id = zone.name
            if source_id in seen:
                continue
            seen.add(source_id)
            sensors.append({
                "source_id": source_id,
                "label": zone_type,
                "celsius": celsius,
                "critical_celsius": None,
            })

    return sensors
