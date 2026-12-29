# tests/test_daily_schedule.py
"""The prod daily job runs on its schedule unattended, and no other target does (F.276, OPS-001).

THE GATE ITSELF IS DRIVEN: each proof reads the committed bundle through the gate's own
observation, then calls the gate on a fixture repository and reads both its exit code and the
reason it announced, so a refusal is shown to come from the rule that fired.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import trigger_timing
from trigger_timing import JOB, TARGETS_FILE, TIMING, observe

ROOT = Path(__file__).resolve().parent.parent
PROD = "prod"
DECLARED = (
    'contract = "trigger-timing/v1"\n'
    'job = "daily"\n'
    'quartz_cron_expression = "0 0 21 * * ?"\n'
    'timezone_id = "America/New_York"\n'
    "max_concurrent_runs = 1\n"
)
JOB_TEXT = (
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
UNPAUSED = (
    "    resources:\n"
    "      jobs:\n"
    "        daily:\n"
    "          schedule:\n"
    "            pause_status: UNPAUSED\n"
)
STAGING = "  staging:\n    mode: production\n"
DEV = "targets:\n  dev:\n    mode: development\n"
TARGETS = DEV + STAGING + "  prod:\n    mode: production\n" + UNPAUSED


def _gated(root: Path, targets: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    (root / "resources").mkdir(parents=True)
    (root / "contracts").mkdir()
    (root / JOB).write_text(JOB_TEXT, encoding="utf-8")
    (root / TIMING).write_text(DECLARED, encoding="utf-8")
    (root / TARGETS_FILE).write_text(targets, encoding="utf-8")
    code = trigger_timing.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_the_prod_daily_schedule_is_unpaused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.276: prod unpauses the committed schedule; a prod left paused is refused, naming it."""
    committed = observe(ROOT)
    assert committed.job is not None, committed
    assert committed.job.targets[PROD] == "UNPAUSED", committed.job.targets
    code, said = _gated(tmp_path / "kept", TARGETS, capsys)
    assert code == 0, said
    code, said = _gated(tmp_path / "paused", TARGETS.replace(UNPAUSED, ""), capsys)
    assert code != 0, said
    assert "daily is not unpaused on prod" in said, said


def test_every_other_target_keeps_the_schedule_paused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.276: no target but prod runs the committed schedule; staging unpausing it is refused."""
    committed = observe(ROOT)
    assert committed.job is not None, committed
    others = {name: state for name, state in committed.job.targets.items() if name != PROD}
    assert others, committed.job.targets
    assert set(others.values()) == {"PAUSED"}, others
    unpaused = TARGETS.replace(STAGING, STAGING + UNPAUSED)
    code, said = _gated(tmp_path / "staging", unpaused, capsys)
    assert code != 0, said
    assert "daily is not paused on staging" in said, said
