# tests/test_bi_004_pre.py
"""The daily refresh is proven by three unattended runs, gated before merge (D.28, BI-004).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import refresh_runs
from check_all import GATES, selected
from refresh_runs import REFRESH

GATE = ("scripts/refresh_runs.py",)
DECLARED = (
    'contract = "refresh-runs/v1"\n'
    "unattended_runs = 3\n"
    'trigger = "PERIODIC"\n'
    'dashboard_task = "LAST"\n'
    'upstream_failure = "NO_REFRESH"\n'
    'tile_on_failure = "LAST_GOOD_BATCH"\n'
)
MISSING = DECLARED.replace('trigger = "PERIODIC"\n', "")
WRONG = DECLARED.replace("unattended_runs = 3", 'unattended_runs = "three"')
BREACHES = [
    pytest.param(
        "unattended_runs = 3",
        "unattended_runs = 2",
        "three unattended scheduled runs must prove the daily refresh",
        id="count",
    ),
    pytest.param(
        'trigger = "PERIODIC"',
        'trigger = "ONE_TIME"',
        "each proving run must be a PERIODIC trigger, never a manual run",
        id="trigger",
    ),
    pytest.param(
        'dashboard_task = "LAST"',
        'dashboard_task = "FIRST"',
        "the dashboard task must be the daily job's last task",
        id="position",
    ),
    pytest.param(
        'upstream_failure = "NO_REFRESH"',
        'upstream_failure = "REFRESH_ANYWAY"',
        "an upstream failure must run no refresh",
        id="failure",
    ),
    pytest.param(
        'tile_on_failure = "LAST_GOOD_BATCH"',
        'tile_on_failure = "PARTIAL_BATCH"',
        "the tile must keep the last good batch after a failure",
        id="tile",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / REFRESH).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = refresh_runs.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_bi_004_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.28: the gate exits non-zero when a proving run is a manual one-time run, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('trigger = "PERIODIC"', 'trigger = "ONE_TIME"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "each proving run must be a PERIODIC trigger, never a manual run" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_bi_004_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """D.28: every rule of runs.refresh_runs fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_refresh_runs_gate_runs_in_ci() -> None:
    """D.28: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_refresh_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.28: a refresh declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert REFRESH in said, said
