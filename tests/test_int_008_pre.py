# tests/test_int_008_pre.py
"""Jobs share the Free Edition quota by declared coordination, gated before merge (F.34, INT-008).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import run_coordination
from check_all import GATES, selected
from run_coordination import COORDINATION

GATE = ("scripts/run_coordination.py",)
DECLARED = (
    'contract = "run-coordination/v1"\n'
    "job_task_limit = 5\n"
    "max_concurrent_runs = 1\n"
    'queueing = "ENABLED"\n'
    'heavy_runs_end = "20:30"\n'
    'statuses = ["DELAYED", "QUOTA_BLOCKED"]\n'
    'priority = "OPERATING_POLICY"\n'
)
MISSING = DECLARED.replace('queueing = "ENABLED"\n', "")
WRONG = DECLARED.replace("max_concurrent_runs = 1", 'max_concurrent_runs = "one"')
BREACHES = [
    pytest.param(
        "job_task_limit = 5",
        "job_task_limit = 6",
        "jobs must stay within the 5 concurrent job tasks Free Edition allows",
        id="tasks",
    ),
    pytest.param(
        "max_concurrent_runs = 1",
        "max_concurrent_runs = 2",
        "every job must run with at most 1 concurrent run",
        id="concurrency",
    ),
    pytest.param(
        'queueing = "ENABLED"',
        'queueing = "DISABLED"',
        "a run beyond the limit must queue",
        id="queue",
    ),
    pytest.param(
        'heavy_runs_end = "20:30"',
        'heavy_runs_end = "20:45"',
        "a heavy run must end by 20:30 ET, before the daily job",
        id="slot",
    ),
    pytest.param(
        '["DELAYED", "QUOTA_BLOCKED"]',
        '["DELAYED"]',
        "a held or stopped run must report DELAYED or QUOTA_BLOCKED",
        id="statuses",
    ),
    pytest.param(
        'priority = "OPERATING_POLICY"',
        'priority = "PREEMPTION"',
        "priority must be an operating policy, never preemption",
        id="priority",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / COORDINATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = run_coordination.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_int_008_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.34: the gate exits non-zero when a job allows 2 concurrent runs, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace("max_concurrent_runs = 1", "max_concurrent_runs = 2")
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "every job must run with at most 1 concurrent run" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_int_008_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.34: every rule of runs.run_coordination fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_run_coordination_gate_runs_in_ci() -> None:
    """F.34: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_coordination_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.34: a coordination declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert COORDINATION in said, said
