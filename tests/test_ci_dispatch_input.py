# tests/test_ci_dispatch_input.py
"""The gate accepts a dispatched head before any caller requires it (F.134).

F.131 dispatches the gate from the base with the head as an input. GitHub checks a dispatch's
inputs against the workflow on the ref it runs, so develop's workflow declares the input first.
It is optional, and an empty head falls back to the run's own commit, so today's pr, which
dispatches on the head ref with no input, keeps working.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
FALLBACK = "${{ inputs.head || github.sha }}"


def _workflow() -> dict[Any, Any]:
    loaded = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict), loaded
    return loaded


def test_the_gate_accepts_a_dispatched_head_without_requiring_it() -> None:
    workflow = _workflow()
    # YAML 1.1 READS A BARE `on` AS TRUE, so PyYAML keys the triggers by the boolean.
    triggers = workflow["on"] if "on" in workflow else workflow[True]
    head = triggers["workflow_dispatch"]["inputs"]["head"]
    assert head["required"] is False, head
    assert head["type"] == "string", head


def test_the_gate_checks_out_and_reports_the_dispatched_head_or_its_own_commit() -> None:
    jobs = _workflow()["jobs"]
    checkouts = [
        step
        for step in jobs["check"]["steps"]
        if str(step.get("uses", "")).startswith("actions/checkout@")
    ]
    assert checkouts, jobs["check"]["steps"]
    assert all(step["with"]["ref"] == FALLBACK for step in checkouts), checkouts
    mirrors = [job for job in jobs.values() if job.get("name") == "mirror quality gate"]
    assert len(mirrors) == 1, list(jobs)
    assert mirrors[0]["steps"][0]["env"]["SHA"] == FALLBACK, mirrors[0]["steps"][0]
