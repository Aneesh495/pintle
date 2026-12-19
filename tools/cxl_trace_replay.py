#!/usr/bin/env python3
"""
PINTLE: Compute Express Link (CXL 3.1) Coherent Memory Pool Controller
File: tools/cxl_trace_replay.py
Description: PCIe and CXL 3.1 protocol trace replayer and benchmark harness,
             measuring latency distributions and tail percentile metrics.

Author: Aneesh Krishna Parthasarathy
License: ISC License
"""

import random
import argparse
from itertools import pairwise
from typing import List, Tuple

class TraceRecord:
    def __init__(self, cycle: int, host_id: int, opcode: str, addr: int):
        self.cycle = cycle
        self.host_id = host_id
        self.opcode = opcode
        self.addr = addr

def generate_synthetic_trace(num_records: int = 1000, *, rng=None) -> List[TraceRecord]:
    if rng is None:
        rng = random
    trace = []
    # Hot cache line for contention benchmarking
    hot_line = 0x0000000000008000
    current_cycle = 0

    for i in range(num_records):
        current_cycle += rng.randint(1, 4)
        host_id = rng.randint(0, 3)

        # 20% contention on hot lock variable, 80% independent memory traffic
        if rng.random() < 0.20:
            addr = hot_line
            opcode = "WRITE" if rng.random() < 0.5 else "READ"
        else:
            line_idx = rng.randint(0, 511)
            addr = line_idx * 64
            opcode = "READ" if rng.random() < 0.7 else "WRITE"

        trace.append(TraceRecord(current_cycle, host_id, opcode, addr))

    return trace

def replay_trace(trace: List[TraceRecord], *, rng=None) -> dict:
    if not trace:
        raise ValueError("trace must contain at least one transaction")
    if any(later.cycle < earlier.cycle for earlier, later in pairwise(trace)):
        raise ValueError("trace cycle order must be nondecreasing")
    if rng is None:
        rng = random
    latencies = []
    completion = {}  # addr -> latest modeled completion cycle

    for rec in trace:
        # Simulate queuing and directory lookup
        base_latency = 12 # Read hit latency
        pending_until = completion.get(rec.addr, rec.cycle)
        if rec.opcode == "WRITE":
            base_latency = 16 # Write + Back-Invalidation latency
            if rec.cycle < pending_until:
                # Add serialization penalty for in-flight conflict
                base_latency += 18

        latency = base_latency + rng.randint(0, 4)
        latencies.append(latency)
        completion[rec.addr] = max(pending_until, rec.cycle + latency)

    latencies.sort()
    n = len(latencies)

    def percentile(rank: int) -> int:
        # Nearest-rank percentiles use a 1-based ceiling, including when
        # the rank is already an exact integer.
        return latencies[(n * rank + 99) // 100 - 1]

    p50 = percentile(50)
    p90 = percentile(90)
    p99 = percentile(99)
    avg = sum(latencies) / n

    return {
        "total_records": n,
        "p50_cycles": p50,
        "p90_cycles": p90,
        "p99_cycles": p99,
        "avg_cycles": avg,
        "min_cycles": latencies[0],
        "max_cycles": latencies[-1]
    }

def positive_count(value: str) -> int:
    try:
        count = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("transaction count must be a positive integer") from error
    if count <= 0:
        raise argparse.ArgumentTypeError("transaction count must be a positive integer")
    return count


def main():
    parser = argparse.ArgumentParser(description="Replay a synthetic CXL transaction trace.")
    parser.add_argument("--transactions", type=positive_count, default=2500,
                        help="number of synthetic transactions (default: %(default)s)")
    parser.add_argument("--seed", type=int, help="reproduce the synthetic trace and replay jitter")
    args = parser.parse_args()
    rng = random.Random(args.seed)
    print("==================================================================")
    print("PINTLE: CXL 3.1 Trace Replay Benchmark & Tail Latency Profiler")
    print("==================================================================")

    records = generate_synthetic_trace(args.transactions, rng=rng)
    print(f"[Trace] Generated {len(records)} synthetic CXL 3.1 memory transactions.")
    print("[Replay] Executing trace through simulated directory cache and fabric...")

    metrics = replay_trace(records, rng=rng)

    print("\n------------------ Latency Profiling Report ------------------")
    if args.seed is not None:
        print(f"  Seed:                     {args.seed}")
    print(f"  Total Transactions:       {metrics['total_records']}")
    print(f"  Minimum Latency:          {metrics['min_cycles']:2d} cycles")
    print(f"  Mean Latency:             {metrics['avg_cycles']:5.2f} cycles")
    print(f"  50th Percentile (p50):    {metrics['p50_cycles']:2d} cycles")
    print(f"  90th Percentile (p90):    {metrics['p90_cycles']:2d} cycles")
    print(f"  99th Percentile (p99):    {metrics['p99_cycles']:2d} cycles")
    print(f"  Maximum Tail Latency:     {metrics['max_cycles']:2d} cycles")
    print("--------------------------------------------------------------")
    print("[Pass] Synthetic trace replay completed.\n")

if __name__ == "__main__":
    main()
