# tests/test_evidence.py
"""Rubric deliverables, evidenced from the code: G.4 records the coordinator and every role.

Every proof drives the gate's real entry point, on the committed record and on broken copies.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import group_record
from check_all import GATES, selected
from group_record import DECLARATION, ROLES

GATE = ("scripts/group_record.py",)
ROLE_IDS = (
    "data-engineer-platform",
    "data-engineer-ingestion",
    "data-architect",
    "bi-analyst",
    "data-scientist-model",
    "data-scientist-scoring",
)
DECLARED = (
    'contract = "group/v1"\n'
    'coordinator = "data-architect"\n'
    'backup = "data-engineer-platform"\n'
    'agreed_in = ["channel", "group-information-form"]\n'
)
MISSING = DECLARED.replace('backup = "data-engineer-platform"\n', "")
WRONG = DECLARED.replace('coordinator = "data-architect"', "coordinator = 7")
BREACHES = [
    pytest.param(
        'coordinator = "data-architect"',
        'coordinator = "leader"',
        "the coordinator is one of the declared roles",
        id="coordinator",
    ),
    pytest.param(
        'backup = "data-engineer-platform"',
        'backup = "data-architect"',
        "the coordinator's backup is another declared role",
        id="backup",
    ),
    pytest.param(
        '["channel", "group-information-form"]',
        '["channel"]',
        "the coordinator is agreed on group-information-form",
        id="agreed",
    ),
]


def _roles(ids: tuple[str, ...]) -> str:
    rows = "".join(f'  {{ id = "{role}", title = "role" }},\n' for role in ids)
    return f"roles = [\n{rows}]\n"


def _repo(root: Path, declared: str | None, roles: tuple[str, ...] = ROLE_IDS) -> Path:
    (root / "contracts").mkdir(parents=True)
    (root / ROLES).write_text(_roles(roles), encoding="utf-8")
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = group_record.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_the_coordinator_and_roles_are_recorded(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """G.4: the committed record passes its gate; a coordinator outside the roles is refused."""
    code, said = _gated(group_record.ROOT, capsys)
    assert code == 0, said
    broken = DECLARED.replace('coordinator = "data-architect"', 'coordinator = "leader"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the coordinator is one of the declared roles" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_g4_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """G.4: every rule of runs.group fires on its own breach."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_a_team_missing_a_role_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """G.4: five declared roles cannot record six members' roles."""
    code, said = _gated(_repo(tmp_path, DECLARED, ROLE_IDS[:-1]), capsys)
    assert code != 0, said
    assert "every member's role is recorded" in said, said


def test_the_group_record_gate_runs_in_ci() -> None:
    """G.4: wired, not just written: one gate, selected by CI in either toolchain."""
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
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_group_record_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """G.4: a record that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
