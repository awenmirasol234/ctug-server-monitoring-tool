from pathlib import Path
import tempfile
import unittest

from app.collectors.cpu import calculate_usage
from app.collectors.docker import cpu_percent, parse_stats
from app.collectors.disk import parse_mounts
from app.collectors.memory import parse_meminfo
from app.collectors.network import NetworkRates, parse_net_dev
from app.collectors.processes import cpu_percent as process_cpu_percent
from app.collectors.sensors import collect as collect_sensors
from app.collectors.system import collect as collect_system


class CollectorCalculationTests(unittest.TestCase):
    def test_docker_cpu_and_stats_handle_first_sample_missing_and_reset(self):
        old = {"cpu_stats": {"cpu_usage": {"total_usage": 100}, "system_cpu_usage": 1000, "online_cpus": 2}}
        new = {"cpu_stats": {"cpu_usage": {"total_usage": 300}, "system_cpu_usage": 2000, "online_cpus": 2},
               "memory_stats": {"usage": 1000, "limit": 4096, "stats": {"inactive_file": 100}},
               "networks": {"eth0": {"rx_bytes": 22, "tx_bytes": 55}},
               "blkio_stats": {"io_service_bytes_recursive": [{"op": "Read", "value": 32}, {"op": "Write", "value": 64}]}}
        self.assertIsNone(cpu_percent(new, None))
        self.assertEqual(cpu_percent(new, old), 40)
        self.assertIsNone(cpu_percent(old, new))
        parsed = parse_stats(new, old)
        self.assertEqual(parsed["memory_bytes"], 900)
        self.assertEqual(parsed["network_rx_bytes"], 22)
        self.assertEqual(parsed["block_write_bytes"], 64)
        self.assertIsNone(parse_stats({"cpu_stats": {}, "memory_stats": {}})["memory_bytes"])

    def test_cpu_first_sample_and_counter_reset_are_unavailable(self):
        self.assertIsNone(calculate_usage(None, [10, 1, 4, 20, 2]))
        self.assertIsNone(calculate_usage([10, 1, 4, 20], [9, 1, 4, 20]))
        result = calculate_usage([10, 0, 5, 20, 0], [20, 0, 10, 35, 0])
        self.assertAlmostEqual(result["usage_percent"], 50)
        self.assertAlmostEqual(result["idle_percent"], 50)

    def test_memory_uses_available_and_handles_missing_swap(self):
        values = parse_meminfo("MemTotal: 100 kB\nMemFree: 10 kB\nMemAvailable: 40 kB\nBuffers: 3 kB\n")
        self.assertEqual(values["used_bytes"], 60 * 1024)
        self.assertEqual(values["swap_used_bytes"], 0)
        self.assertEqual(values["buffers_bytes"], 3 * 1024)
        self.assertEqual(parse_meminfo("malformed"), {})

    def test_network_parser_rates_first_sample_and_reset(self):
        text = "Inter-| Receive | Transmit\n face |bytes packets errs drop fifo frame compressed multicast|bytes packets errs drop fifo colls carrier compressed\neth0: 100 2 0 0 0 0 0 0 200 3 0 0 0 0 0 0\n"
        counters = parse_net_dev(text)
        rates = NetworkRates()
        first = rates.update(counters, 10)["eth0"]
        self.assertIsNone(first["rx_bytes_per_second"])
        self.assertIsNone(first["rx_packets_per_second"])
        changed = {"eth0": {**counters["eth0"], "rx_bytes": 160, "tx_bytes": 230, "rx_packets": 11, "tx_packets": 6}}
        result = rates.update(changed, 13)["eth0"]
        self.assertEqual(result["rx_bytes_per_second"], 20)
        self.assertEqual(result["rx_packets_per_second"], 3)
        self.assertEqual(result["tx_packets_per_second"], 1)
        reset = {"eth0": {**changed["eth0"], "rx_bytes": 1, "rx_packets": 0}}
        reset_res = rates.update(reset, 14)["eth0"]
        self.assertIsNone(reset_res["rx_bytes_per_second"])
        self.assertIsNone(reset_res["rx_packets_per_second"])
        self.assertNotIn("gone", rates.update({}, 15))

    def test_mount_parser_excludes_pseudo_filesystems_and_unescapes_spaces(self):
        mounts = parse_mounts(
            "1 0 8:1 / / rw - ext4 /dev/sda1 rw\n"
            "2 1 0:2 / /proc rw - proc proc rw\n"
            "3 1 7:1 / /snap/core20/1 ro - squashfs /dev/loop0 ro\n"
            "4 1 0:3 / /var/lib/docker/overlay2/abc/merged rw - overlay overlay rw\n"
            "5 1 8:2 / /srv/data\\040dir rw - xfs /dev/sdb1 rw\n"
        )
        self.assertEqual(mounts, [("/dev/sda1", "/", "ext4"), ("/dev/sdb1", "/srv/data dir", "xfs")])

    def test_process_cpu_first_sample_reset_and_zero_elapsed(self):
        self.assertIsNone(process_cpu_percent(None, 10, 1, 100))
        self.assertEqual(process_cpu_percent(100, 200, 2, 100), 50)
        self.assertIsNone(process_cpu_percent(200, 100, 2, 100))
        self.assertIsNone(process_cpu_percent(100, 110, 0, 100))

    def test_sensors_parses_hwmon_thermal_and_ignores_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(collect_sensors(root), [])
            hw = root / "class" / "hwmon" / "hwmon0"
            hw.mkdir(parents=True)
            (hw / "name").write_text("coretemp\n")
            (hw / "temp1_input").write_text("45200\n")
            (hw / "temp1_label").write_text("Package id 0\n")
            (hw / "temp1_crit").write_text("100000\n")
            (hw / "temp2_input").write_text("not-a-number\n")

            tz = root / "class" / "thermal" / "thermal_zone0"
            tz.mkdir(parents=True)
            (tz / "type").write_text("acpitz\n")
            (tz / "temp").write_text("38500\n")

            readings = collect_sensors(root)
            self.assertEqual(len(readings), 2)
            self.assertEqual(readings[0], {
                "source_id": "hwmon0:temp1",
                "label": "coretemp (Package id 0)",
                "celsius": 45.2,
                "critical_celsius": 100.0,
            })
            self.assertEqual(readings[1], {
                "source_id": "thermal_zone0",
                "label": "acpitz",
                "celsius": 38.5,
                "critical_celsius": None,
            })

    def test_system_reads_host_proc_and_os_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp) / "proc"
            host = Path(tmp) / "host"
            (proc / "sys/kernel").mkdir(parents=True)
            (host / "etc").mkdir(parents=True)
            (proc / "uptime").write_text("1234.5 500.0\n")
            (proc / "sys/kernel/hostname").write_text("ubuntu-prod\n")
            (proc / "sys/kernel/osrelease").write_text("6.8.0-45-generic\n")
            (proc / "cpuinfo").write_text("processor\t: 0\nprocessor\t: 1\nprocessor\t: 2\nprocessor\t: 3\n")
            (host / "etc/os-release").write_text('PRETTY_NAME="Ubuntu 24.04.1 LTS"\n')

            info = collect_system(proc, host)
            self.assertEqual(info["hostname"], "ubuntu-prod")
            self.assertEqual(info["kernel"], "6.8.0-45-generic")
            self.assertEqual(info["cpu_count"], 4)
            self.assertEqual(info["os"], "Ubuntu 24.04.1 LTS")
            self.assertAlmostEqual(info["uptime_seconds"], 1234.5)


if __name__ == "__main__":
    unittest.main()
