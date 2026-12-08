# scripts/benchmark_correctness_run.py
"""OPS-005 is proven where the run executes (F.62, OPS-005 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed benchmark
protocol every layout is timed by. benchmark-correctness/v1 validates it at the boundary, and
runs.benchmark_correctness, the policy the merge gate asks, decides it again before a layout is
timed. A protocol that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from benchmark_correctness import SUBJECT, BenchmarkCorrectness, judge, observe
from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "benchmark-correctness:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, BenchmarkCorrectness, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "benchmark_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.62): the protocol each layout on this target is gated and timed by."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the benchmark protocol cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "benchmark_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"each layout on {target} passes its correctness gate before it is timed"
    return enforce(announce(COMMAND, decision, "benchmark_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
