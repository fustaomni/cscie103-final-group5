# tests/test_load_bearing_tally.py
"""F.121: the load-bearing tally is counted from plan:status's own decision.

THE GATE ITSELF IS DRIVEN: each proof calls the tally's entry point on a fixture repository,
handing it the step states plan:status would decide, and reads both its exit code and the reason
it announced, so a count or a refusal is shown to come from runs.load_bearing_tally.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import pytest

import load_bearing_tally
import obligation_plan

ORDER = """
[[steps]]
n = 1
c = "SRC-001"
o = "PRE"

[[steps]]
n = 2
c = "SRC-001"
o = "RUN"
"""

PLAN = """
[[steps]]
id = "C.10"
title = "Gate the source approvals before merge"

[[steps]]
id = "C.20"
title = "Hold the source approvals where the run executes"
"""


def _repo(root: Path, mapped: Mapping[int, str]) -> Path:
    rows = "".join(f'\n[[obligations]]\nn = {n}\nstep = "{step}"\n' for n, step in mapped.items())
    files = {
        obligation_plan.DECLARATION: f'contract = "obligation-plan/v1"\n{rows}',
        obligation_plan.ORDER: ORDER,
        obligation_plan.PLAN: PLAN,
    }
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    return root


def _tallied(
    root: Path, states: Mapping[str, str], capsys: pytest.CaptureFixture[str]
) -> tuple[int, str]:
    code = load_bearing_tally.main(root=root, states=lambda _: states)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_the_tally_counts_each_obligation_from_the_plan_status_decision(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.121: an obligation counts only when plan:status decided every step of it done."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"})
    code, said = _tallied(root, {"C.10": "done", "C.20": "in_progress"}, capsys)
    assert code == 0, said
    assert said.startswith("1 of 2 "), said
    code, said = _tallied(root, {"C.10": "done", "C.20": "done"}, capsys)
    assert code == 0, said
    assert said.startswith("2 of 2 "), said


def test_an_obligation_with_no_step_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.121: an obligation the mapping gives no step is refused, never counted or skipped."""
    root = _repo(tmp_path, {1: "C.10"})
    code, said = _tallied(root, {"C.10": "done", "C.20": "done"}, capsys)
    assert code != 0, said
    assert "obligation 2 (SRC-001 RUN) is named by no plan step" in said, said


def test_a_step_plan_status_did_not_decide_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.121: a mapped step missing from plan:status's decision is refused, never counted."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"})
    code, said = _tallied(root, {"C.10": "done"}, capsys)
    assert code != 0, said
    assert "obligation 2 maps to a step plan:status did not decide" in said, said


@pytest.mark.parametrize(
    "failure", [OSError("gone"), ValueError("bad"), KeyError("absent"), RuntimeError("gh")]
)
def test_a_tally_whose_plan_status_cannot_be_read_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """F.121: a plan status the tally cannot read is refused, never counted as zero."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"})

    def unreadable(_: Path) -> Mapping[str, str]:
        raise failure

    code = load_bearing_tally.main(root=root, states=unreadable)
    said = str(json.loads(capsys.readouterr().out or "{}").get("message", ""))
    assert code != 0, said
    assert "cannot be read" in said, said


def test_a_malformed_mapping_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.121: a mapping missing its contract field is refused at the boundary."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"})
    malformed = '[[obligations]]\nn = 1\nstep = "C.10"\n'
    (root / obligation_plan.DECLARATION).write_text(malformed, encoding="utf-8")
    code, said = _tallied(root, {"C.10": "done", "C.20": "done"}, capsys)
    assert code != 0, said
    assert "cannot be read" in said, said
