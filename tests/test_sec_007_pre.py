# tests/test_sec_007_pre.py
"""The security rubric's six-property verdict is gated before merge (D.22, SEC-007).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import security_rubric
from check_all import GATES, selected
from security_rubric import RUBRIC

GATE = ("scripts/security_rubric.py",)
DECLARED = (
    'contract = "security-rubric/v1"\n'
    'claimed = "NOT YET VERIFIED"\n'
    'group_kind = "account"\n'
    'grantees = ["harju_readers", "other_counties_readers"]\n'
    'member_groups = ["harju_readers", "other_counties_readers"]\n'
    'tested_users = ["harju_reader", "other_counties_reader"]\n'
    "[properties]\n"
    'groups_exist = "UNCOLLECTED"\n'
    'membership = "UNCOLLECTED"\n'
    'privileges = "UNCOLLECTED"\n'
    'authorized_rows = "UNCOLLECTED"\n'
    'nothing_else = "UNCOLLECTED"\n'
    'dashboard = "UNCOLLECTED"\n'
)
MISSING = DECLARED.replace('group_kind = "account"\n', "")
WRONG = DECLARED.replace('dashboard = "UNCOLLECTED"', "dashboard = 3")
BREACHES = [
    pytest.param(
        '"UNCOLLECTED"',
        '"VERIFIED"',
        "the rubric claims NOT YET VERIFIED but its properties give COMPLETE",
        id="unclaimed-complete",
    ),
    pytest.param(
        'group_kind = "account"',
        'group_kind = "local"',
        "the rubric claims NOT YET VERIFIED but its properties give PARTIAL",
        id="local-groups",
    ),
    pytest.param(
        'grantees = ["harju_readers", "other_counties_readers"]',
        'grantees = ["harju_readers"]',
        "the grantees are not the groups whose membership was tested",
        id="grantees",
    ),
    pytest.param(
        'tested_users = ["harju_reader", "other_counties_reader"]',
        'tested_users = ["harju_reader"]',
        "rows and the dashboard were read by 1 user, not two",
        id="one-user",
    ),
]


def _repo(root: Path, rubric: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if rubric is not None:
        (root / RUBRIC).write_text(rubric, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = security_rubric.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_sec_007_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.22: the gate exits non-zero when the rubric claims COMPLETE over a FALSE property."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = (
        DECLARED.replace('"UNCOLLECTED"', '"VERIFIED"')
        .replace('dashboard = "VERIFIED"', 'dashboard = "FALSE"')
        .replace('claimed = "NOT YET VERIFIED"', 'claimed = "COMPLETE"')
    )
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the rubric claims COMPLETE but its properties give FAIL" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_sec_007_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """D.22: every rule of runs.security_rubric fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_security_rubric_gate_runs_in_ci() -> None:
    """D.22: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_security_rubric_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.22: a rubric declaration that cannot be validated is refused, naming it; never passed."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert RUBRIC in said, said
