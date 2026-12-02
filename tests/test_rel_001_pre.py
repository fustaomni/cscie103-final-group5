# tests/test_rel_001_pre.py
"""A batch's outcomes are kept separate before merge (F.41, REL-001).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import batch_outcomes
from batch_outcomes import DECLARATION
from check_all import GATES, selected

GATE = ("scripts/batch_outcomes.py",)
DECLARED = (
    'contract = "batch-outcomes/v1"\n'
    "outcomes = ["
    '"data_correctness", "publication", "security", "refresh", "job_run", "rubric"]\n'
    'data_correctness = ["PASSED", "FAILED"]\n'
    'publication = ["PUBLISHED", "REJECTED"]\n'
    'security = ["AUTO_VERIFIED", "MANUAL_VERIFIED", "INCOMPLETE", "HOLD"]\n'
    'refresh = ["REFRESHED", "STALE", "FAILED"]\n'
    'job_run = ["SUCCEEDED", "FAILED", "TIMED_OUT"]\n'
    'rubric = ["COMPLETE", "PARTIAL", "NOT_MET", "PENDING"]\n'
    'combined = "NEVER_ONE_SUCCESS"\n'
    'published_implies_security = "NEVER"\n'
)
MISSING = DECLARED.replace('published_implies_security = "NEVER"\n', "")
WRONG = DECLARED.replace('data_correctness = ["PASSED", "FAILED"]', 'data_correctness = "PASSED"')
BREACHES = [
    pytest.param(
        '"job_run", "rubric"]',
        '"job_run"]',
        "a batch reports six separate outcomes",
        id="outcomes",
    ),
    pytest.param(
        'data_correctness = ["PASSED", "FAILED"]',
        'data_correctness = ["PASSED"]',
        "data correctness is PASSED or FAILED",
        id="data",
    ),
    pytest.param(
        '["PUBLISHED", "REJECTED"]',
        '["PUBLISHED"]',
        "publication is PUBLISHED or REJECTED",
        id="publication",
    ),
    pytest.param(
        '"INCOMPLETE", "HOLD"]',
        '"INCOMPLETE"]',
        "security is auto-verified, manual-verified, incomplete or on hold",
        id="security",
    ),
    pytest.param(
        '["REFRESHED", "STALE", "FAILED"]',
        '["REFRESHED"]',
        "refresh is REFRESHED, STALE or FAILED",
        id="refresh",
    ),
    pytest.param(
        '"FAILED", "TIMED_OUT"]',
        '"FAILED"]',
        "a job run is SUCCEEDED, FAILED or TIMED_OUT",
        id="job-run",
    ),
    pytest.param(
        '"NOT_MET", "PENDING"]',
        '"NOT_MET"]',
        "the rubric is COMPLETE, PARTIAL, NOT_MET or PENDING",
        id="rubric",
    ),
    pytest.param(
        '"NEVER_ONE_SUCCESS"',
        '"ONE_SUCCESS"',
        "a batch never reports one combined success",
        id="combined",
    ),
    pytest.param(
        'published_implies_security = "NEVER"',
        'published_implies_security = "ALWAYS"',
        "publication never implies security passed",
        id="implies",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = batch_outcomes.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_rel_001_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.41: the gate exits non-zero when a batch would report one combined success."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"NEVER_ONE_SUCCESS"', '"ONE_SUCCESS"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a batch never reports one combined success" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_rel_001_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.41: every rule of runs.batch_outcomes fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_batch_outcomes_gate_runs_in_ci() -> None:
    """F.41: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_outcomes_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.41: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
