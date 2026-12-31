# tests/test_scheduled_run_evidence.py
"""F.285: v36's first scheduled prod run, judged from its committed record.

Databricks removes a run after 60 days, so evidence:record saved it to evidence/runs/. The record
is read through typed models and judged: it is the prod daily job's run, it ended TERMINATED
SUCCESS, every task in it succeeded, and no repair ran over it.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import Field

from contract_base import Reading

RUN_ID = 1031709282549523
JOB = "prosumers-daily_gh"
RECORD = Path(__file__).resolve().parent.parent / "evidence" / "runs" / f"{RUN_ID}.json"
SUCCEEDED = ("TERMINATED", "SUCCESS")


class _State(Reading):
    life_cycle_state: str
    result_state: str | None = None


class _Task(Reading):
    task_key: str
    state: _State


class _Attempt(Reading):
    kind: str = Field(alias="type")
    state: _State


class _Run(Reading):
    run_id: int
    run_name: str
    state: _State
    tasks: tuple[_Task, ...]
    repair_history: tuple[_Attempt, ...] = ()


def _ended_well(state: _State) -> bool:
    return (state.life_cycle_state, state.result_state) == SUCCEEDED


def _problems(run: _Run) -> list[str]:
    """Every way the record falls short of a clean scheduled run; empty when it holds."""
    found: list[str] = []
    if run.run_id != RUN_ID:
        found.append(f"run {run.run_id} is not run {RUN_ID}")
    if run.run_name != JOB:
        found.append(f"run of {run.run_name}, not {JOB}")
    if not _ended_well(run.state):
        found.append(f"run ended {run.state.result_state}")
    if not run.tasks:
        found.append("no task recorded")
    found.extend(
        f"task {task.task_key} ended {task.state.result_state}"
        for task in run.tasks
        if not _ended_well(task.state)
    )
    repairs = [attempt.kind for attempt in run.repair_history if attempt.kind != "ORIGINAL"]
    if repairs:
        found.append(f"repaired: {repairs}")
    return found


def _recorded() -> _Run:
    return _Run.model_validate_json(RECORD.read_text(encoding="utf-8"))


def test_the_first_scheduled_v36_run_succeeded_in_every_task() -> None:
    """F.285: the committed record shows a clean run of all sixteen tasks."""
    run = _recorded()
    assert _problems(run) == [], _problems(run)
    assert len(run.tasks) == 16, [task.task_key for task in run.tasks]


def test_a_recorded_run_with_a_failed_task_is_refused() -> None:
    """F.285: the judgement bites; one failed task in the same record is named."""
    run = _recorded()
    failed = _State(life_cycle_state="TERMINATED", result_state="FAILED")
    first = run.tasks[0].model_copy(update={"state": failed})
    broken = run.model_copy(update={"tasks": (first, *run.tasks[1:])})
    assert _problems(broken) == [f"task {first.task_key} ended FAILED"], _problems(broken)
