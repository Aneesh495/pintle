import re
import subprocess
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "cxl_trace_replay.py"


sys.path.insert(0, str(ROOT / "tools"))
from cxl_trace_replay import TraceRecord, replay_trace


class TraceReplayTiming(unittest.TestCase):
    def replay(self, *events):
        with patch("cxl_trace_replay.random.randint", return_value=0):
            return replay_trace([TraceRecord(cycle, host, opcode, addr)
                                 for cycle, host, opcode, addr in events])

    def test_empty_trace_has_a_clear_error(self):
        with self.assertRaisesRegex(ValueError, "trace must contain at least one transaction"):
            self.replay()

    def test_backward_simulation_time_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "cycle order must be nondecreasing"):
            self.replay((10, 0, "READ", 64), (9, 1, "WRITE", 64))

    def test_same_cycle_events_are_retained(self):
        metrics = self.replay((10, 0, "READ", 64), (10, 1, "WRITE", 64))
        self.assertEqual(metrics["total_records"], 2)
        self.assertEqual(metrics["max_cycles"], 34)

    def test_completed_same_line_request_no_longer_contends(self):
        metrics = self.replay((0, 0, "READ", 64), (12, 1, "WRITE", 64))
        self.assertEqual(metrics["max_cycles"], 16)

    def test_overlapping_same_line_write_still_contends(self):
        metrics = self.replay((0, 0, "READ", 64), (11, 1, "WRITE", 64))
        self.assertEqual(metrics["max_cycles"], 34)

    def test_shorter_read_does_not_hide_outstanding_write(self):
        metrics = self.replay((0, 0, "WRITE", 64), (1, 1, "READ", 64),
                              (14, 2, "WRITE", 64))
        self.assertEqual(metrics["max_cycles"], 34)

    def test_different_line_remains_independent(self):
        metrics = self.replay((0, 0, "WRITE", 64), (1, 1, "WRITE", 128))
        self.assertEqual(metrics["max_cycles"], 16)

    def test_tail_metrics_use_nearest_rank_without_advancing_at_integer_boundaries(self):
        events = [(cycle, 0, "READ", cycle * 64) for cycle in range(99)]
        events.append((99, 0, "WRITE", 99 * 64))
        metrics = self.replay(*events)
        self.assertEqual(metrics["p99_cycles"], 12)
        self.assertEqual(metrics["max_cycles"], 16)
        pair = self.replay((0, 0, "READ", 64), (1, 0, "WRITE", 128))
        self.assertEqual(pair["p50_cycles"], 12)
        self.assertEqual(pair["p90_cycles"], 16)


class TraceReplayCLI(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=ROOT, capture_output=True, text=True, timeout=10,
        )

    def test_transaction_argument_controls_report(self):
        result = self.run_cli("--transactions", "3")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(re.search(r"Total Transactions:\s+(\d+)", result.stdout)[1], "3")

    def test_rejects_empty_negative_and_unknown_requests(self):
        for args in (("--transactions", "0"), ("--transactions", "-1"), ("--bogus",)):
            with self.subTest(args=args):
                result = self.run_cli(*args)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("usage:", result.stderr)
                self.assertNotIn("Latency Profiling Report", result.stdout)

    def test_seed_makes_the_entire_trace_report_reproducible(self):
        args = ("--transactions", "65", "--seed", "17")
        first = self.run_cli(*args)
        second = self.run_cli(*args)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        self.assertIn("Seed:                     17", first.stdout)
        different = self.run_cli("--transactions", "65", "--seed", "41")
        self.assertEqual(different.returncode, 0, different.stderr)
        means = [re.search(r"Mean Latency:\s+(\S+)", run.stdout)[1]
                 for run in (first, different)]
        self.assertNotEqual(means[0], means[1])

    def test_default_uses_2500_transactions(self):
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(re.search(r"Total Transactions:\s+(\d+)", result.stdout)[1], "2500")


if __name__ == "__main__":
    unittest.main()
