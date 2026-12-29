# tests/test_ops_001_pre.py
"""Daily trigger and timing are gated before merge (F.28, A.14, OPS-001).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import trigger_timing
from check_all import GATES, selected
from trigger_timing import JOB, TARGETS_FILE, TIMING

GATE = ("scripts/trigger_timing.py",)
DECLARED = (
    'contract = "trigger-timing/v1"\n'
    'job = "daily"\n'
    'quartz_cron_expression = "0 0 21 * * ?"\n'
    'timezone_id = "America/New_York"\n'
    "max_concurrent_runs = 1\n"
)
MISSING = DECLARED.replace('timezone_id = "America/New_York"\n', "")
WRONG = DECLARED.replace("max_concurrent_runs = 1\n", 'max_concurrent_runs = "one"\n')
BUNDLE = (
    "resources:\n"
    "  jobs:\n"
    "    daily:\n"
    "      max_concurrent_runs: 1\n"
    "      queue:\n"
    "        enabled: true\n"
    "      schedule:\n"
    '        quartz_cron_expression: "0 0 21 * * ?"\n'
    "        timezone_id: America/New_York\n"
    "        pause_status: PAUSED\n"
)
# F.276: the bundle's targets, prod alone unpausing the schedule, as databricks.yml declares them.
TARGETS = (
    "targets:\n"
    "  dev:\n"
    "    mode: development\n"
    "  prod:\n"
    "    mode: production\n"
    "    resources:\n"
    "      jobs:\n"
    "        daily:\n"
    "          schedule:\n"
    "            pause_status: UNPAUSED\n"
)
BREACHES = [
    pytest.param(
        '"0 0 21 * * ?"',
        '"0 0 9 * * ?"',
        "daily is not scheduled at 0 0 21 * * ?",
        id="cron",
    ),
    pytest.param(
        "        pause_status: PAUSED\n",
        "",
        "daily does not state whether its schedule is paused",
        id="pause-unstated",
    ),
    pytest.param(
        "max_concurrent_runs: 1",
        "max_concurrent_runs: 2",
        "daily does not allow exactly 1 concurrent run",
        id="concurrency",
    ),
    pytest.param(
        "enabled: true",
        "enabled: false",
        "daily does not queue a run that finds it busy",
        id="queue",
    ),
    pytest.param(
        BUNDLE,
        "resources:\n  jobs: {}\n",
        "the bundle declares no job daily",
        id="no-job",
    ),
]


def _repo(root: Path, timing: str | None, bundle: str) -> Path:
    (root / "resources").mkdir(parents=True)
    (root / JOB).write_text(bundle, encoding="utf-8")
    (root / TARGETS_FILE).write_text(TARGETS, encoding="utf-8")
    if timing is not None:
        (root / "contracts").mkdir()
        (root / TIMING).write_text(timing, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = trigger_timing.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ops_001_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.28: the gate exits non-zero for a schedule moved out of Eastern time, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED, BUNDLE), capsys)
    assert code == 0, said
    broken = BUNDLE.replace("timezone_id: America/New_York", "timezone_id: UTC")
    code, said = _gated(_repo(tmp_path / "broken", DECLARED, broken), capsys)
    assert code != 0, said
    assert "daily is not scheduled in America/New_York" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ops_001_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.28: every rule of runs.trigger_timing fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED, BUNDLE.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_trigger_timing_gate_runs_in_ci() -> None:
    """F.28: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_timing_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.28: a timing declaration that cannot be validated is refused, naming it; never passed."""
    code, said = _gated(_repo(tmp_path / "repo", text, BUNDLE), capsys)
    assert code != 0, said
    assert TIMING in said, said
