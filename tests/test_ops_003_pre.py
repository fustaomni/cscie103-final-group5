# tests/test_ops_003_pre.py
"""Daily deadline and outage semantics are gated before merge (F.33, OPS-003).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import daily_deadline
from check_all import GATES, selected
from daily_deadline import DEADLINE, JOB

GATE = ("scripts/daily_deadline.py",)
DECLARED = (
    'contract = "daily-deadline/v1"\n'
    'job = "prosumers_daily"\n'
    'deadline = "23:00"\n'
    'timezone_id = "America/New_York"\n'
    'statuses = ["ON_TIME", "LATE", "MISSED", "TIMED_OUT"]\n'
)
MISSING = DECLARED.replace('deadline = "23:00"\n', "")
WRONG = DECLARED.replace('["ON_TIME", "LATE", "MISSED", "TIMED_OUT"]', '"ON_TIME"')
BUNDLE = (
    "resources:\n"
    "  jobs:\n"
    "    prosumers_daily:\n"
    "      timeout_seconds: 7200\n"
    "      schedule:\n"
    '        quartz_cron_expression: "0 0 21 * * ?"\n'
    "        timezone_id: America/New_York\n"
)
BREACHES = [
    pytest.param(
        "timezone_id: America/New_York\n",
        "timezone_id: UTC\n",
        "prosumers_daily is not scheduled in America/New_York",
        id="zone",
    ),
    pytest.param(
        '"0 0 21 * * ?"',
        '"0 0/30 * * * ?"',
        "prosumers_daily has no fixed daily start",
        id="start",
    ),
    pytest.param(
        "      timeout_seconds: 7200\n",
        "",
        "prosumers_daily states no job timeout",
        id="no-timeout",
    ),
    pytest.param(
        "timeout_seconds: 7200",
        "timeout_seconds: 0",
        "prosumers_daily states no job timeout",
        id="zero-timeout",
    ),
    pytest.param(
        "    prosumers_daily:\n",
        "    other_job:\n",
        "the bundle declares no job prosumers_daily",
        id="no-job",
    ),
    pytest.param(
        ', "TIMED_OUT"]',
        "]",
        "the deadline declares no status TIMED_OUT",
        id="statuses",
    ),
]


def _repo(root: Path, deadline: str | None, bundle: str) -> Path:
    (root / "resources").mkdir(parents=True)
    (root / JOB).write_text(bundle, encoding="utf-8")
    if deadline is not None:
        (root / "contracts").mkdir()
        (root / DEADLINE).write_text(deadline, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = daily_deadline.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ops_003_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.33: the gate exits non-zero when a run can outlast its deadline, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED, BUNDLE), capsys)
    assert code == 0, said
    broken = BUNDLE.replace("timeout_seconds: 7200", "timeout_seconds: 10800")
    code, said = _gated(_repo(tmp_path / "broken", DECLARED, broken), capsys)
    assert code != 0, said
    assert "prosumers_daily can still be running after its deadline" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ops_003_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.33: every rule of runs.daily_deadline fires on its own breach, through the gate."""
    declared, bundle = DECLARED.replace(before, after), BUNDLE.replace(before, after)
    code, said = _gated(_repo(tmp_path, declared, bundle), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_daily_deadline_gate_runs_in_ci() -> None:
    """F.33: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_deadline_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.33: a deadline declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text, BUNDLE), capsys)
    assert code != 0, said
    assert DEADLINE in said, said
