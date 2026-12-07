# tests/test_obligation_plan.py
"""Every obligation of the load-bearing order is a plan step (F.27).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. The last proof drives it on the committed repository itself.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import obligation_plan
from check_all import GATES, selected
from obligation_plan import DECLARATION, ORDER, PLAN

GATE = ("scripts/obligation_plan.py",)
ORDERED = (
    'contract = "load-bearing-order/v1"\n'
    "steps = [\n"
    '  { n = 1, c = "GOV-001", o = "PRE", pre = [] },\n'
    '  { n = 2, c = "GOV-002", o = "PRE", pre = [] },\n'
    "]\n"
)
PLANNED = (
    'contract = "project-plan/v1"\n'
    "[[threads]]\n"
    'id = "C"\n'
    'title = "Data architecture"\n'
    "[[threads]]\n"
    'id = "F"\n'
    'title = "Orchestration"\n'
    "[[steps]]\n"
    'id = "C.1"\n'
    'title = "The contracts gate holds"\n'
    'thread = "C"\n'
    'done_when = [{ kind = "path", path = "contracts" }]\n'
    "[[steps]]\n"
    'id = "F.110"\n'
    'title = "A test is never weakened (GOV-002 PRE, load-bearing step 2)"\n'
    'thread = "F"\n'
    'done_when = [{ kind = "path", path = "contracts" }]\n'
)
MAPPED = (
    'contract = "obligation-plan/v1"\n'
    "obligations = [\n"
    '  { n = 1, step = "C.1" },\n'
    '  { n = 2, step = "F.110" },\n'
    "]\n"
)


def _repo(root: Path, mapped: str | None, ordered: str = ORDERED, planned: str = PLANNED) -> Path:
    (root / "contracts").mkdir(parents=True)
    (root / "context").mkdir(parents=True)
    (root / ORDER).write_text(ordered, encoding="utf-8")
    (root / PLAN).write_text(planned, encoding="utf-8")
    if mapped is not None:
        (root / DECLARATION).write_text(mapped, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = obligation_plan.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_an_obligation_no_step_names_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.27: the gate exits non-zero when an obligation of the order has no plan step."""
    code, said = _gated(_repo(tmp_path / "kept", MAPPED), capsys)
    assert code == 0, said
    unplanned = MAPPED.replace('  { n = 2, step = "F.110" },\n', "")
    code, said = _gated(_repo(tmp_path / "broken", unplanned), capsys)
    assert code != 0, said
    assert "obligation 2 (GOV-002 PRE) is named by no plan step" in said, said


def test_a_mapped_step_missing_from_the_plan_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.27: a mapping row naming a step the plan does not hold is refused, naming the step."""
    absent = MAPPED.replace('"C.1"', '"Z.9"')
    code, said = _gated(_repo(tmp_path, absent), capsys)
    assert code != 0, said
    assert "obligation 1 maps to Z.9, a step the plan does not hold" in said, said


def test_a_step_naming_another_obligation_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.27: an obligation mapped to a step whose title names another obligation is refused."""
    crossed = MAPPED.replace('{ n = 1, step = "C.1" }', '{ n = 1, step = "F.110" }')
    code, said = _gated(_repo(tmp_path, crossed), capsys)
    assert code != 0, said
    assert "obligation 1 maps to F.110, whose title names another obligation" in said, said


def test_a_mapping_row_the_order_lacks_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.27: a mapping row for an obligation the order does not hold is refused."""
    stray = MAPPED.replace("]\n", '  { n = 3, step = "C.1" },\n]\n')
    code, said = _gated(_repo(tmp_path, stray), capsys)
    assert code != 0, said
    assert "the mapping names obligation 3, which the order does not hold" in said, said


def test_a_step_naming_an_obligation_the_mapping_omits_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.152: a step whose title names an obligation is mapped to it, or the plan is refused."""
    claimed = PLANNED + (
        "[[steps]]\n"
        'id = "C.2"\n'
        'title = "The contracts gate is enforced (GOV-001 PRE, load-bearing step 1)"\n'
        'thread = "C"\n'
        'done_when = [{ kind = "path", path = "contracts" }]\n'
    )
    code, said = _gated(_repo(tmp_path / "untraced", MAPPED, planned=claimed), capsys)
    assert code != 0, said
    assert "plan step C.2 names an obligation the mapping does not map to it" in said, said
    traced = MAPPED.replace("]\n", '  { n = 1, step = "C.2" },\n]\n')
    code, said = _gated(_repo(tmp_path / "traced", traced, planned=claimed), capsys)
    assert code == 0, said


def test_an_empty_order_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """F.27: an order with no obligations is refused rather than passing with nothing checked."""
    empty = 'contract = "load-bearing-order/v1"\nsteps = []\n'
    code, said = _gated(_repo(tmp_path, MAPPED, ordered=empty), capsys)
    assert code != 0, said
    assert "the load-bearing order holds no obligation to plan" in said, said


def test_every_committed_obligation_is_planned(capsys: pytest.CaptureFixture[str]) -> None:
    """F.27: on the committed repository every one of the order's obligations is planned."""
    code = obligation_plan.main()
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    assert code == 0, said
    assert "all 279 obligations are planned" in said, said


def test_the_obligation_plan_gate_runs_in_ci() -> None:
    """F.27: wired, not just written: one gate, selected by CI in either toolchain."""
    gates = [spec for spec in GATES if spec.command[-1:] == GATE]
    assert len(gates) == 1, GATES
    (gate,) = gates
    assert gate.runs_in_ci, gate
    for toolchain in ("nix", "mise"):
        ran = selected(GATES, hooks=False, ci=True, toolchain=toolchain)
        assert gate in ran, (toolchain, [spec.name for spec in ran])


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="absent"),
        pytest.param("contract = [\n", id="not-toml"),
        pytest.param('contract = "obligation-plan/v1"\n', id="missing-field"),
        pytest.param(MAPPED.replace("n = 1,", 'n = "one",'), id="wrong-type"),
    ],
)
def test_a_malformed_obligation_plan_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.27: a mapping that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
