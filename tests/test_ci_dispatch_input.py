# tests/test_ci_dispatch_input.py
"""The gate accepts a dispatched head before any caller requires it (F.134).

F.131 dispatches the gate from the base with the head as an input. GitHub checks a dispatch's
inputs against the workflow on the ref it runs, so develop's workflow declares the input first.
It is optional, and an empty head falls back to the run's own commit, so today's pr, which
dispatches on the head ref with no input, keeps working.
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
FALLBACK = "${{ inputs.head || github.sha }}"


def _mapping(value: object) -> dict[object, object]:
    assert isinstance(value, dict), value
    return value


def _list(value: object) -> list[object]:
    assert isinstance(value, list), value
    return value


def _workflow() -> dict[object, object]:
    return _mapping(yaml.safe_load(WORKFLOW.read_text(encoding="utf-8")))


def test_the_gate_accepts_a_dispatched_head_without_requiring_it() -> None:
    workflow = _workflow()
    # YAML 1.1 READS A BARE `on` AS TRUE, so PyYAML keys the triggers by the boolean.
    triggers = _mapping(workflow["on"] if "on" in workflow else workflow[True])
    inputs = _mapping(_mapping(triggers["workflow_dispatch"])["inputs"])
    head = _mapping(inputs["head"])
    assert head["required"] is False, head
    assert head["type"] == "string", head


def test_the_gate_checks_out_and_reports_the_dispatched_head_or_its_own_commit() -> None:
    jobs = _mapping(_workflow()["jobs"])
    steps = [_mapping(step) for step in _list(_mapping(jobs["check"])["steps"])]
    checkouts = [s for s in steps if str(s.get("uses", "")).startswith("actions/checkout@")]
    # EXACTLY ONE CHECKOUT, AND IT IS THE FALLBACK: an empty or a second checkout fails here.
    assert [_mapping(s["with"]).get("ref") for s in checkouts] == [FALLBACK], checkouts
    named = [_mapping(job) for job in jobs.values()]
    mirrors = [job for job in named if job.get("name") == "mirror quality gate"]
    assert len(mirrors) == 1, list(jobs)
    posted = _mapping(_list(mirrors[0]["steps"])[0])
    assert _mapping(posted["env"])["SHA"] == FALLBACK, posted
