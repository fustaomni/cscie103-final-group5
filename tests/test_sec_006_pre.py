# tests/test_sec_006_pre.py
"""Security hold state and recovery is gated before merge (D.21, SEC-006).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import security_hold
from check_all import GATES, selected
from security_hold import DECLARATION

GATE = ("scripts/security_hold.py",)
DECLARED = (
    'contract = "security-hold/v1"\n'
    'hold_entry = "REVOKE_AND_RECORD_WINDOW"\n'
    'remediation = "PR_PASSING_SEVEN_CASES_ON_CI"\n'
    'reverify_grants = "PROBE_PRINCIPALS_ONLY"\n'
    'failed_reverify = "REVOKE_AND_KEEP_PAUSED"\n'
    'restore = "BUNDLE_GRANTS_AND_USER_RERUN"\n'
    'replacement_job = "NEVER_RESTORES"\n'
    'transitions = "LOGGED_WITH_REASON_OPERATOR_EVIDENCE"\n'
)
MISSING = DECLARED.replace('transitions = "LOGGED_WITH_REASON_OPERATOR_EVIDENCE"\n', "")
WRONG = DECLARED.replace('restore = "BUNDLE_GRANTS_AND_USER_RERUN"', "restore = 1")
BREACHES = [
    pytest.param(
        '"REVOKE_AND_RECORD_WINDOW"',
        '"KEEP_SERVING"',
        "a failed probe revokes SELECT and records its reason and window",
        id="entry",
    ),
    pytest.param(
        '"PR_PASSING_SEVEN_CASES_ON_CI"',
        '"HOTFIX_IN_PRODUCTION"',
        "remediation is a pull request whose seven cases pass on prosumers_ci",
        id="remediation",
    ),
    pytest.param(
        '"PROBE_PRINCIPALS_ONLY"',
        '"ALL_READERS"',
        "re-verification re-grants SELECT to the two probe principals only",
        id="reverify",
    ),
    pytest.param(
        '"REVOKE_AND_KEEP_PAUSED"',
        '"RESUME_SCHEDULE"',
        "a failed re-verification revokes again and keeps the schedule paused",
        id="failed-reverify",
    ),
    pytest.param(
        '"BUNDLE_GRANTS_AND_USER_RERUN"',
        '"MANUAL_GRANT"',
        "access is restored only by the bundle's grants and both users' rerun",
        id="restore",
    ),
    pytest.param(
        '"NEVER_RESTORES"',
        '"RESTORES_ON_SUCCESS"',
        "a successful replacement job alone never restores access",
        id="replacement",
    ),
    pytest.param(
        '"LOGGED_WITH_REASON_OPERATOR_EVIDENCE"',
        '"UNLOGGED"',
        "every transition is logged with its reason, operator and evidence",
        id="transitions",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = security_hold.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_sec_006_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.21: the gate exits non-zero when a replacement job alone may restore access."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"NEVER_RESTORES"', '"RESTORES_ON_SUCCESS"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a successful replacement job alone never restores access" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_sec_006_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """D.21: every rule of runs.security_hold fires on its own breach, through the gate."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_security_hold_gate_runs_in_ci() -> None:
    """D.21: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_security_hold_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.21: a hold declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
