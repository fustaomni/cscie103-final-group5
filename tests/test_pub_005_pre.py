# tests/test_pub_005_pre.py
"""Publish ledger and fault recovery is gated before merge (B.46, PUB-005).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import publish_ledger
from check_all import GATES, selected
from publish_ledger import DECLARATION

GATE = ("scripts/publish_ledger.py",)
DECLARED = (
    'contract = "publish-ledger/v1"\n'
    'authority = "ONE_ROW_PER_PUBLICATION_ID"\n'
    'first_state = "PUBLISHED_NOT_PROBED"\n'
    'missing_row = "INSERTED_AT_NEXT_RUN_START"\n'
    'unprobed = "PROBED_BEFORE_NEW_WORK"\n'
    'republish = "NEVER"\n'
    'failed_probe = "SECURITY_HOLD"\n'
    'failed_refresh = "REFRESH_INCOMPLETE"\n'
)
MISSING = DECLARED.replace('failed_refresh = "REFRESH_INCOMPLETE"\n', "")
WRONG = DECLARED.replace('republish = "NEVER"', 'republish = ["NEVER"]')
BREACHES = [
    pytest.param(
        '"ONE_ROW_PER_PUBLICATION_ID"',
        '"ROW_PER_ATTEMPT"',
        "the ledger holds at most one authoritative row per publication_id",
        id="authority",
    ),
    pytest.param(
        '"PUBLISHED_NOT_PROBED"',
        '"VERIFIED"',
        "the publish task writes PUBLISHED and NOT_PROBED right after the commit",
        id="first-state",
    ),
    pytest.param(
        '"INSERTED_AT_NEXT_RUN_START"',
        '"LEFT_MISSING"',
        "the next run inserts a ledger row a crash left missing",
        id="missing-row",
    ),
    pytest.param(
        '"PROBED_BEFORE_NEW_WORK"',
        '"PROBED_LATER"',
        "a NOT_PROBED batch is probed before any new work",
        id="unprobed",
    ),
    pytest.param(
        '"NEVER"',
        '"ON_RETRY"',
        "a published batch is never published again",
        id="republish",
    ),
    pytest.param(
        '"SECURITY_HOLD"',
        '"UNPUBLISHED"',
        "a failed probe leaves the batch PUBLISHED on SECURITY_HOLD",
        id="failed-probe",
    ),
    pytest.param(
        '"REFRESH_INCOMPLETE"',
        '"REPUBLISHED"',
        "a failed refresh leaves the batch PUBLISHED and REFRESH_INCOMPLETE",
        id="failed-refresh",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = publish_ledger.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_pub_005_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.46: the gate exits non-zero when a published batch may be published again."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"NEVER"', '"ON_RETRY"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a published batch is never published again" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_pub_005_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.46: every rule of runs.publish_ledger fires on its own breach, through the gate."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_publish_ledger_gate_runs_in_ci() -> None:
    """B.46: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_publish_ledger_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.46: a ledger declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
