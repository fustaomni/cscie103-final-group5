# tests/test_rel_002_pre.py
"""The grader shared/restricted evidence handoff is gated before merge (F.42, REL-002).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import grader_handoff
from check_all import GATES, selected
from grader_handoff import DECLARATION

GATE = ("scripts/grader_handoff.py",)
DECLARED = (
    'contract = "grader-handoff/v1"\n'
    'levels = "SHARED_AND_RESTRICTED"\n'
    'shared_location = "REPO_DOCS_EVIDENCE_NO_LOGIN"\n'
    'shared_contents = "ALLOWLISTED_ROWS_AND_SALTED_COMMITMENTS"\n'
    'restricted_level = "PER_USER_VOLUME_READABLE_BY_ITS_GROUP"\n'
    'county_values = "NEVER_IN_REPO"\n'
    'export_listing = "GENERATED_BY_EXECUTED_AS_CLASSIFICATION_READERS_REVIEWED"\n'
    'independent_trace = "NON_AUTHOR_TRACES_FROM_SHARED_LEVEL"\n'
    'hold_trace = "PUBLISHED_AND_SECURITY_HOLD_NEVER_VERIFIED"\n'
    'batch_outcome = "SIX_SEPARATE_FIELDS"\n'
)
MISSING = DECLARED.replace('batch_outcome = "SIX_SEPARATE_FIELDS"\n', "")
WRONG = DECLARED.replace('levels = "SHARED_AND_RESTRICTED"', "levels = 2")
BREACHES = [
    pytest.param(
        '"SHARED_AND_RESTRICTED"',
        '"SHARED_ONLY"',
        "evidence has two levels, shared and restricted",
        id="levels",
    ),
    pytest.param(
        '"REPO_DOCS_EVIDENCE_NO_LOGIN"',
        '"WORKSPACE_LOGIN"',
        "the shared level lives in repo docs/evidence/ with no login",
        id="location",
    ),
    pytest.param(
        '"ALLOWLISTED_ROWS_AND_SALTED_COMMITMENTS"',
        '"RAW_PROBE_OUTPUT"',
        "the shared level holds only allowlisted rows and salted commitments",
        id="shared",
    ),
    pytest.param(
        '"PER_USER_VOLUME_READABLE_BY_ITS_GROUP"',
        '"ANY_READER"',
        "each user's per-county result sits in a Volume readable only by that user's group",
        id="restricted",
    ),
    pytest.param(
        '"NEVER_IN_REPO"',
        '"IN_REPO"',
        "no per-county value enters the repo",
        id="county",
    ),
    pytest.param(
        '"GENERATED_BY_EXECUTED_AS_CLASSIFICATION_READERS_REVIEWED"',
        '"UNLISTED"',
        "each export lists generated_by, executed_as, classification and readers, reviewed",
        id="export",
    ),
    pytest.param(
        '"NON_AUTHOR_TRACES_FROM_SHARED_LEVEL"',
        '"AUTHOR_ONLY"',
        "a teammate who did not write the evaluator traces it from the shared level alone",
        id="trace",
    ),
    pytest.param(
        '"PUBLISHED_AND_SECURITY_HOLD_NEVER_VERIFIED"',
        '"VERIFIED"',
        "the security-hold trace shows PUBLISHED and SECURITY_HOLD, never VERIFIED",
        id="hold",
    ),
    pytest.param(
        '"SIX_SEPARATE_FIELDS"',
        '"ONE_SUCCESS"',
        "a batch outcome is six separate fields, never one SUCCESS",
        id="outcome",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = grader_handoff.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_rel_002_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.42: the gate exits non-zero when a per-county value may enter the repo."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"NEVER_IN_REPO"', '"IN_REPO"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "no per-county value enters the repo" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_rel_002_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.42: every rule of runs.grader_handoff fires on its own breach, through the gate."""
    assert DECLARED.count(before) == 1, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_grader_handoff_gate_runs_in_ci() -> None:
    """F.42: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_grader_handoff_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.42: a handoff declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
