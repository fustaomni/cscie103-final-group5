# scripts/bootstrap.py
"""bootstrap -- bring a fresh workspace to deployable, in dependency order (D.357).

Ported from cscie103-olap-oltp's bootstrap. THE ORDER IS EXECUTABLE, NOT REMEMBERED: the
catalog first, because bootstrap:identity grants on it; identity next, because the bundle
names its groups and principal; the deploy last. Each runs once: the hub's identity step
grants at catalog level only, so it needs nothing the deploy creates, unlike the sibling's.

A FAILED STEP ENDS THE RUN. The steps after it are not attempted, and the run is judged by
policy, which names the step that failed. Each step runs through the recorded task runner,
so every one of them leaves its own evidence.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal

from command_outcome import announce
from contract_base import Contract
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "bootstrap"
POLICY = ROOT / "policies" / "runs" / "bootstrap"
ENTRYPOINT = "data.runs.bootstrap.deny"
STEPS = ("bootstrap:catalog", "bootstrap:identity", "bundle:deploy")

Runner = Callable[[str], int]


class StepRun(Contract):
    task: str
    exit_code: int


class BootstrapRun(Contract):
    """bootstrap-run/v1: every step that ran, in order, with how it ended."""

    contract: Literal["bootstrap-run/v1"] = "bootstrap-run/v1"
    steps: tuple[StepRun, ...]


class BootstrapResult(Contract):
    outcome: Literal["finished", "failed"]
    message: str
    run: BootstrapRun
    decision: Decision


def run_bootstrap(runner: Runner) -> BootstrapResult:
    """Run each step in order, stopping at the first that fails."""
    ran: list[StepRun] = []
    for task in STEPS:
        code = runner(task)
        ran.append(StepRun(task=task, exit_code=code))
        if code != 0:
            break
    run = BootstrapRun(steps=tuple(ran))
    found = evaluate(run, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        return BootstrapResult(outcome="failed", message=reasons(found), run=run, decision=decision)
    message = f"bootstrap finished: {', '.join(STEPS)}"
    return BootstrapResult(outcome="finished", message=message, run=run, decision=decision)


def _run_task(task: str) -> int:
    """One step through the recorded runner, so it leaves its own run record."""
    return subprocess.run(["mise", "run", "run", task], cwd=ROOT, check=False).returncode


def main(argv: Sequence[str] | None = None) -> int:
    del argv
    result = run_bootstrap(_run_task)
    code = (
        refusal_code(result.decision, "bootstrap_failed")
        if result.outcome == "failed"
        else "bootstrap_finished"
    )
    data = result.model_dump(mode="json")
    return enforce(announce("bootstrap", result.decision, code, result.message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
