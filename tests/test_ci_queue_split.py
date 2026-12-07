# tests/test_ci_queue_split.py
"""The spark leg's gates run in the merge queue, not on every pull request push (F.151).

Both legs ran in full on a pull request and again on its merge group, so each pull request paid
for the spark proofs twice. The queue decides every merge on the current base, so the spark gates
are skipped for pull_request alone. A skipped step reports success, so these proofs evaluate the
step's own condition for every event and leg: the queue, push and dispatch must run it.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
EVENTS = ("pull_request", "merge_group", "push", "workflow_dispatch")
CLAUSE = re.compile(r"([\w.]+) (==|!=) '([\w-]+)'")


def _workflow() -> dict[object, object]:
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    loaded: dict[object, object] = yaml.safe_load(text)
    return loaded


def _condition() -> str:
    """The `if` of the check job's check:ci step; absent, the step always runs."""
    jobs = _workflow()["jobs"]
    assert isinstance(jobs, dict), jobs
    steps = jobs["check"]["steps"]
    named = [step for step in steps if step.get("name") == "mise run check:ci"]
    assert len(named) == 1, named
    return str(named[0].get("if", "true"))


def _runs(condition: str, job: str, event: str) -> bool:
    """Evaluate a disjunction of `name == 'value'` and `name != 'value'` clauses."""
    if condition == "true":
        return True
    values = {"matrix.job": job, "github.event_name": event}
    held: list[bool] = []
    for clause in nonempty([part.strip() for part in condition.split("||")]):
        found = CLAUSE.fullmatch(clause)
        assert found is not None, f"unreadable clause {clause!r} in {condition!r}"
        name, operator, literal = found.groups()
        held.append((values[name] == literal) == (operator == "=="))
    return any(held)


def test_the_spark_gates_run_wherever_a_merge_is_decided() -> None:
    """F.151: the queue, a push to develop or main, and a dispatch run the spark gates."""
    condition = _condition()
    for event in nonempty([event for event in EVENTS if event != "pull_request"]):
        assert _runs(condition, "spark", event), (event, condition)


def test_the_spark_gates_are_skipped_on_a_pull_request_push() -> None:
    """F.151: on pull_request alone the spark leg skips its gates; the queue runs them."""
    assert not _runs(_condition(), "spark", "pull_request"), _condition()


def test_the_gate_leg_runs_on_every_event() -> None:
    """F.151: the gate leg is never skipped, so a pull request still gets its full gate."""
    condition = _condition()
    for event in nonempty(list(EVENTS)):
        assert _runs(condition, "gate", event), (event, condition)


def test_the_queue_still_requires_every_leg() -> None:
    """F.151: merge_group still triggers the gate, and the required check reads every leg."""
    workflow = _workflow()
    triggers = workflow.get("on", workflow.get(True))
    assert isinstance(triggers, dict) and "merge_group" in triggers, triggers
    jobs = workflow["jobs"]
    assert isinstance(jobs, dict), jobs
    quality = jobs["quality"]
    assert (quality["name"], quality["needs"], quality["if"]) == (
        "quality gate",
        "check",
        "always()",
    ), quality
    runs = [step["run"] for step in quality["steps"]]
    assert runs == ['test "$RESULT" = success'], runs
