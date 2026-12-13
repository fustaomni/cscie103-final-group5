# tests/test_secure_task.py
"""The daily job secures the reader tables before verify judges them (F.218).

secure_gold binds the county row filter to report_published and grants the two reader groups;
verify refuses a report_published that no filter protects, so the task sits between gold_merge,
which creates the tables, and verify, in the declared DAG and in the job alike.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import job_dag

ROOT = Path(__file__).resolve().parents[1]
SECURE = "secure_gold"
TASK = "\n        - task_key: "


def _ancestors(edges: dict[str, tuple[str, ...]], task: str) -> set[str]:
    seen: set[str] = set()
    todo = list(edges[task])
    while todo:
        one = todo.pop()
        if one not in seen:
            seen.add(one)
            todo.extend(edges[one])
    return seen


def _edges() -> tuple[dict[str, tuple[str, ...]], dict[str, tuple[str, ...]]]:
    observed = job_dag.observe()
    declared = {item.task: tuple(item.upstream) for item in observed.declared}
    job = {item.task: tuple(item.depends_on) for item in observed.job}
    return declared, job


def _block(task: str) -> list[str]:
    text = (ROOT / "resources" / "daily_job.yml").read_text(encoding="utf-8")
    _, found, rest = text.partition(f"{TASK}{task}\n")
    assert found, f"resources/daily_job.yml has no {task} task"
    return [line.strip() for line in rest.split(TASK, 1)[0].splitlines()]


def test_verify_waits_on_the_secure_task() -> None:
    """F.218: verify runs only after secure_gold, in the contract and in the job."""
    declared, job = _edges()
    assert SECURE in _ancestors(declared, "verify"), "job-dag.toml lets verify skip secure_gold"
    assert SECURE in _ancestors(job, "verify"), "daily_job.yml lets verify skip secure_gold"


def test_the_secure_task_runs_secure_gold() -> None:
    """F.218: the task follows gold_merge and runs the secure_gold entry point."""
    declared, job = _edges()
    assert declared[SECURE] == job[SECURE] == ("gold_merge",)
    assert f"entry_point: {SECURE}" in _block(SECURE)
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    points: dict[str, str] = dict(project.get("scripts", {}))
    for group in project.get("entry-points", {}).values():
        points.update(group)
    assert points[SECURE] == "prosumers_pipeline.gold.secure:main"
