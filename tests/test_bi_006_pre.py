# tests/test_bi_006_pre.py
"""The daily refresh and recovery verdicts are gated before merge (D.30, BI-006).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import refresh_verdict
from check_all import GATES, selected
from refresh_verdict import DECLARATION

GATE = ("scripts/refresh_verdict.py",)
DECLARED = (
    'contract = "refresh-verdict/v1"\n'
    'verdicts = "DAILY_REFRESH_AND_RECOVERY_NEVER_FOLDED"\n'
    'on_time = "BOTH_VIEWERS_FRESH_BY_THE_2330_REFRESH"\n'
    'late_recovery = "ONLY_AFTER_A_SUCCESSFUL_0630_CATCH_UP"\n'
    'schedule = "AN_ATTEMPT_NOT_EVIDENCE"\n'
    'timestamps = "NEVER_REWRITTEN"\n'
    'acceptance = "DATA_SECURITY_AND_REFRESH_ON_THREE_UNATTENDED_RUNS"\n'
)
MISSING = DECLARED.replace('schedule = "AN_ATTEMPT_NOT_EVIDENCE"\n', "")
WRONG = DECLARED.replace('timestamps = "NEVER_REWRITTEN"', "timestamps = 0")
BREACHES = [
    pytest.param(
        '"DAILY_REFRESH_AND_RECOVERY_NEVER_FOLDED"',
        '"ONE_SUCCESS_VERDICT"',
        "daily refresh and recovery are two verdicts, never folded",
        id="folded",
    ),
    pytest.param(
        '"BOTH_VIEWERS_FRESH_BY_THE_2330_REFRESH"',
        '"JOB_SUCCEEDED"',
        "on time means both viewers are fresh by the 11:30 PM refresh",
        id="on-time",
    ),
    pytest.param(
        '"ONLY_AFTER_A_SUCCESSFUL_0630_CATCH_UP"',
        '"ANY_LATER_CLICK"',
        "a late viewer is recovered only by a successful 06:30 catch-up",
        id="catch-up",
    ),
    pytest.param(
        '"AN_ATTEMPT_NOT_EVIDENCE"',
        '"SCHEDULED_MEANS_REFRESHED"',
        "a schedule is only an attempt, never evidence of a refresh",
        id="attempt",
    ),
    pytest.param(
        '"NEVER_REWRITTEN"',
        '"REWRITTEN_ON_RECOVERY"',
        "published_at and the deadlines are never rewritten",
        id="rewritten",
    ),
    pytest.param(
        '"DATA_SECURITY_AND_REFRESH_ON_THREE_UNATTENDED_RUNS"',
        '"DATA_ONLY"',
        "the BI item passes only with data, security and refresh on three unattended runs",
        id="acceptance",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = refresh_verdict.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_bi_006_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.30: the gate exits non-zero when a recovery may rewrite the published time."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"NEVER_REWRITTEN"', '"REWRITTEN_ON_RECOVERY"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "published_at and the deadlines are never rewritten" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_bi_006_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """D.30: every rule of runs.refresh_verdict fires on its own breach, through the gate."""
    assert DECLARED.count(before) == 1, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_refresh_verdict_gate_runs_in_ci() -> None:
    """D.30: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_refresh_verdict_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.30: a refresh-verdict declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
