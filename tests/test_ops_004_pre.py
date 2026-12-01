# tests/test_ops_004_pre.py
"""Injected failures repair to a clean run and retries do only what is missing (F.35, OPS-004).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import retry_recovery
from check_all import GATES, selected
from retry_recovery import RECOVERY

GATE = ("scripts/retry_recovery.py",)
DECLARED = (
    'contract = "retry-recovery/v1"\n'
    'writes = ["bronze", "silver", "gold", "predictions", "run_record"]\n'
    'injected_before = ["bronze", "silver", "gold", "predictions", "run_record"]\n'
    'injected_after = ["bronze", "silver", "gold", "predictions", "run_record"]\n'
    "ends_equal_clean_run = true\n"
    "complete_before_writes = false\n"
    'retry_compares = ["staged_checksum", "final_checksum", "bronze_count"]\n'
    "retry_trusts_state_row = false\n"
)
MISSING = DECLARED.replace(
    'writes = ["bronze", "silver", "gold", "predictions", "run_record"]\n', ""
)
WRONG = DECLARED.replace("ends_equal_clean_run = true", 'ends_equal_clean_run = "yes"')
BREACHES = [
    pytest.param(
        'injected_after = ["bronze", "silver", "gold", "predictions", ',
        'injected_after = ["bronze", "silver", "gold", ',
        "no failure is injected after the predictions write",
        id="coverage",
    ),
    pytest.param(
        "complete_before_writes = false",
        "complete_before_writes = true",
        "a batch shows COMPLETE before its writes finish",
        id="early",
    ),
    pytest.param(
        ', "bronze_count"]',
        "]",
        "a retry does not compare bronze_count",
        id="compares",
    ),
    pytest.param(
        "retry_trusts_state_row = false",
        "retry_trusts_state_row = true",
        "a retry trusts the state row alone",
        id="state-row",
    ),
]


def _repo(root: Path, recovery: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if recovery is not None:
        (root / RECOVERY).write_text(recovery, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = retry_recovery.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ops_004_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.35: the gate exits non-zero when a repaired run differs from a clean run."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace("ends_equal_clean_run = true", "ends_equal_clean_run = false")
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a repaired run does not end equal to a clean run" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ops_004_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.35: every rule of runs.retry_recovery fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_retry_recovery_gate_runs_in_ci() -> None:
    """F.35: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_retry_recovery_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.35: a recovery record that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert RECOVERY in said, said
