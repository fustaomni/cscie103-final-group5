# tests/test_ops_002_pre.py
"""Run failure, retries and alerts are gated before merge (F.29, F.3, OPS-002).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import run_budget
from check_all import GATES, selected
from run_budget import BUDGET, JOB

GATE = ("scripts/run_budget.py",)
DECLARED = (
    'contract = "run-budget/v1"\n'
    "job_timeout_seconds = 7200\n"
    "warn_seconds = 3600\n"
    "task_timeout_seconds = 3600\n"
    "max_retries = 1\n"
    "min_retry_interval_millis = 300000\n"
)
MISSING = DECLARED.replace("max_retries = 1\n", "")
WRONG = DECLARED.replace("max_retries = 1\n", 'max_retries = "once"\n')
BUNDLE = (
    "resources:\n"
    "  jobs:\n"
    "    daily:\n"
    "      timeout_seconds: 7200\n"
    "      health:\n"
    "        rules:\n"
    "          - metric: RUN_DURATION_SECONDS\n"
    "            op: GREATER_THAN\n"
    "            value: 3600\n"
    "      email_notifications:\n"
    "        on_failure: [owner]\n"
    "        on_duration_warning_threshold_exceeded: [owner]\n"
    "      webhook_notifications:\n"
    "        on_failure: [{id: slack}]\n"
    "        on_duration_warning_threshold_exceeded: [{id: slack}]\n"
    "      tasks:\n"
    "        - task_key: admit\n"
    "          timeout_seconds: 3600\n"
    "          max_retries: 1\n"
    "          min_retry_interval_millis: 300000\n"
)
BREACHES = [
    pytest.param(
        "      timeout_seconds: 7200\n",
        "      timeout_seconds: 3600\n",
        "daily does not time out at 7200 seconds",
        id="job-timeout",
    ),
    pytest.param(
        "value: 3600",
        "value: 5400",
        "daily does not warn at 3600 seconds",
        id="no-warning",
    ),
    pytest.param(
        "        on_failure: [{id: slack}]\n",
        "        on_failure: []\n",
        "daily has no slack_on_failure alert",
        id="alert-path",
    ),
    pytest.param(
        "          min_retry_interval_millis: 300000\n",
        "",
        "daily.admit does not declare min_retry_interval_millis = 300000",
        id="retry-interval",
    ),
    pytest.param(
        BUNDLE,
        "resources:\n  jobs: {}\n",
        "the bundle declares no job",
        id="no-job",
    ),
]


def _repo(root: Path, budget: str | None, bundle: str) -> Path:
    (root / "resources").mkdir(parents=True)
    (root / JOB).write_text(bundle, encoding="utf-8")
    if budget is not None:
        (root / "contracts").mkdir()
        (root / BUDGET).write_text(budget, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = run_budget.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ops_002_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.29: the gate exits non-zero for a task that does not retry once, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED, BUNDLE), capsys)
    assert code == 0, said
    broken = BUNDLE.replace("max_retries: 1", "max_retries: 0")
    code, said = _gated(_repo(tmp_path / "broken", DECLARED, broken), capsys)
    assert code != 0, said
    assert "daily.admit does not declare max_retries = 1" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ops_002_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.29: every rule of runs.run_budget fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED, BUNDLE.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_run_budget_gate_runs_in_ci() -> None:
    """F.29: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_budget_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.29: a budget that cannot be validated is refused, naming it; never passed."""
    code, said = _gated(_repo(tmp_path / "repo", text, BUNDLE), capsys)
    assert code != 0, said
    assert BUDGET in said, said
