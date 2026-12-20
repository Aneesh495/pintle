"""Verify the simulated telemetry dashboard from outside the checkout."""

from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class DashboardCliTest(unittest.TestCase):
    def test_bandwidth_bars_report_utilization_not_bandwidth(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = subprocess.run([sys.executable, str(ROOT / "tools/telemetry_dashboard.py")],
                                 cwd=tmp, capture_output=True, text=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn("Real-Time Telemetry Monitor", run.stdout)
        self.assertIn("synthetic telemetry", run.stdout.lower())
        slots = re.findall(r"Conflict Slots:\s*(\d+) / (\d+) \(([\d.]+)% occupancy\)", run.stdout)
        self.assertEqual(len(slots), 5)
        for used, capacity, percent in slots:
            self.assertLessEqual(abs(float(percent) - 100 * int(used) / int(capacity)), 0.05)
        lines = re.findall(r"Bandwidth \((Rx|Tx)\):\s*([\d.]+) GB/s\s+\[([= ]+)\]\s+([\d.]+)%", run.stdout)
        self.assertEqual(len(lines), 10)
        for direction, bandwidth, bar, percent in lines:
            with self.subTest(direction=direction, bandwidth=bandwidth):
                self.assertEqual(len(bar), 24)
                expected = float(bandwidth) / 64.0
                self.assertLess(abs(float(percent) - 100.0 * expected), 0.08)
                self.assertIn(bar.count("="), {int(expected * 24 - 0.003),
                                               int(expected * 24 + 0.003)})
        self.assertIn("Telemetry dashboard run completed", run.stdout)


if __name__ == "__main__":
    unittest.main()
