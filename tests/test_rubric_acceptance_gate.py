# tests/test_rubric_acceptance_gate.py
"""F.118: rubric acceptance (GOV-005) is enforced before merge, not only proven.

Every proof drives the gate's real entry point over a copy of contracts/rubric-states.toml and
reads its exit code, which reaches the merge decision, and the reason it announced.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import rubric_acceptance
from check_all import GATES, selected
from rubric_acceptance import ROOT, STATES

GATE = ("scripts/rubric_acceptance.py",)
DECLARED = (ROOT / STATES).read_text(encoding="utf-8")
FORBIDS = 'forbids = ["job_run_id", "mlflow_run_id"]'
MISSING = DECLARED.replace('pending = "PENDING"\n', "")
WRONG = DECLARED.replace('complete = "COMPLETE"', "complete = 1")
BREACHES = [
    pytest.param(
        '  "independently_reviewed",\n',
        "",
        "contracts/rubric-states.toml drops the independently_reviewed state",
        id="states",
    ),
    pytest.param(
        FORBIDS,
        'forbids = ["mlflow_run_id"]',
        "DESIGN_DOCUMENT evidence must forbid job_run_id",
        id="run-id",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / STATES).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = rubric_acceptance.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_gov_005_is_refused_by_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.118: the gate exits non-zero when a document could carry an invented run id."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace(FORBIDS, 'forbids = ["mlflow_run_id"]', 1)
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "DESIGN_DOCUMENT evidence must forbid job_run_id" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_gov_005_declaration_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.118: each declaration rule of runs.rubric_acceptance fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after, 1)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_rubric_acceptance_gate_runs_in_ci() -> None:
    """F.118: wired, not just written: one gate, selected by CI in either toolchain."""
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
        pytest.param("contract = [\\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_rubric_states_file_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.118: a rubric states file that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert STATES in said, said
