from pathlib import Path


def parse_net_dev(text: str) -> dict[str, dict[str, int]]:
    result = {}
    for line in text.splitlines()[2:]:
        if ":" not in line:
            continue
        name, raw = line.split(":", 1)
        fields = raw.split()
        if len(fields) < 16:
            continue
        try:
            values = [int(value) for value in fields[:16]]
        except ValueError:
            continue
        result[name.strip()] = {
            "rx_bytes": values[0], "rx_packets": values[1], "rx_errors": values[2], "rx_drops": values[3],
            "tx_bytes": values[8], "tx_packets": values[9], "tx_errors": values[10], "tx_drops": values[11],
        }
    return result


class NetworkRates:
    def __init__(self):
        self.previous = {}

    def update(self, counters: dict[str, dict[str, int]], now: float) -> dict[str, dict[str, float | int | None]]:
        result = {}
        for interface, values in counters.items():
            previous = self.previous.get(interface)
            elapsed = now - previous[0] if previous else 0
            rx_rate = tx_rate = rx_pps = tx_pps = None
            if previous and elapsed > 0:
                old = previous[1]
                if values["rx_bytes"] >= old["rx_bytes"]:
                    rx_rate = (values["rx_bytes"] - old["rx_bytes"]) / elapsed
                if values["tx_bytes"] >= old["tx_bytes"]:
                    tx_rate = (values["tx_bytes"] - old["tx_bytes"]) / elapsed
                if values["rx_packets"] >= old["rx_packets"]:
                    rx_pps = (values["rx_packets"] - old["rx_packets"]) / elapsed
                if values["tx_packets"] >= old["tx_packets"]:
                    tx_pps = (values["tx_packets"] - old["tx_packets"]) / elapsed
            result[interface] = {
                **values,
                "rx_bytes_per_second": rx_rate,
                "tx_bytes_per_second": tx_rate,
                "rx_packets_per_second": rx_pps,
                "tx_packets_per_second": tx_pps,
            }
            self.previous[interface] = (now, values.copy())
        self.previous = {name: value for name, value in self.previous.items() if name in counters}
        return result


def collect(path: str | Path = "/proc/net/dev") -> dict[str, dict[str, int]]:
    return parse_net_dev(Path(path).read_text())
