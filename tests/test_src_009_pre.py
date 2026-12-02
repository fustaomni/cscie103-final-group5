# tests/test_src_009_pre.py
"""Estonian UTC and DST identity is gated before merge (C.17, SRC-009).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import time_identity
from check_all import GATES, selected
from time_identity import IDENTITY

GATE = ("scripts/time_identity.py",)
SPRING = '[[days]]\ndate = "2023-03-26"\nhours = 23\n'
AUTUMN = '[[days]]\ndate = "2023-10-29"\nhours = 25\n'
DECLARED = (
    'contract = "time-identity/v1"\nzone = "Europe/Tallinn"\nambiguous = "flag"\n' + SPRING + AUTUMN
)
MISSING = DECLARED.replace('zone = "Europe/Tallinn"\n', "")
WRONG = DECLARED.replace("hours = 23", 'hours = "23"')
BREACHES = [
    pytest.param(
        'zone = "Europe/Tallinn"',
        'zone = "UTC"',
        "times convert with UTC, not Europe/Tallinn",
        id="zone",
    ),
    pytest.param(
        "hours = 23",
        "hours = 24",
        "2023-03-26 has 23 local hours in Europe/Tallinn, not 24",
        id="spring",
    ),
    pytest.param(
        'ambiguous = "flag"',
        'ambiguous = "collapse"',
        "the repeated local hour is resolved without a proven rule",
        id="ambiguous",
    ),
    pytest.param(AUTUMN, "", "no autumn change day is declared", id="no-autumn"),
]


def _repo(root: Path, identity: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if identity is not None:
        (root / IDENTITY).write_text(identity, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = time_identity.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_src_009_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """C.17: the gate exits non-zero when the autumn day loses its repeated hour, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace("hours = 25", "hours = 24")
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "2023-10-29 has 25 local hours in Europe/Tallinn, not 24" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_src_009_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """C.17: every rule of runs.time_identity fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_time_identity_gate_runs_in_ci() -> None:
    """C.17: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_time_identity_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """C.17: a time identity that cannot be validated is refused, naming it; never passed."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert IDENTITY in said, said
