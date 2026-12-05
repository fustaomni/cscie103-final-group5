# tests/test_rel_005_pre.py
"""Presentation and course submission are gated before merge (F.45, REL-005).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import course_submission
from check_all import GATES, selected
from course_submission import DECLARATION

GATE = ("scripts/course_submission.py",)
DECLARED = (
    'contract = "course-submission/v1"\n'
    "slides_max = 20\n"
    "present_minutes = 15\n"
    "qa_minutes = 5\n"
    'presenters = "ALL_SIX_LIVE"\n'
    'absent_member = "RECORDED_SEGMENT_PLAYED"\n'
    'submission = "CANVAS_BEFORE_DEADLINE"\n'
    'export_check = "NON_AUTHOR_OPENS_OUTSIDE_WORKSPACE"\n'
    'ratings = "EACH_MEMBER_EMAILS_OWN"\n'
    'group_form = "FILED_FROM_MEETING_LOG"\n'
)
MISSING = DECLARED.replace('group_form = "FILED_FROM_MEETING_LOG"\n', "")
WRONG = DECLARED.replace("slides_max = 20", 'slides_max = "twenty"')
BREACHES = [
    pytest.param(
        "slides_max = 20",
        "slides_max = 21",
        "the deck is at most 20 slides, title plus 19",
        id="slides",
    ),
    pytest.param(
        "present_minutes = 15",
        "present_minutes = 20",
        "the presentation takes 15 minutes",
        id="present",
    ),
    pytest.param(
        "qa_minutes = 5",
        "qa_minutes = 10",
        "Q&A takes 5 minutes",
        id="qa",
    ),
    pytest.param(
        '"ALL_SIX_LIVE"',
        '"SOME_LIVE"',
        "all six members present live",
        id="presenters",
    ),
    pytest.param(
        '"RECORDED_SEGMENT_PLAYED"',
        '"SKIPPED"',
        "an absent member's recorded segment is played in their place",
        id="absent",
    ),
    pytest.param(
        '"CANVAS_BEFORE_DEADLINE"',
        '"LATE"',
        "the Canvas submission completes before its deadline",
        id="canvas",
    ),
    pytest.param(
        '"NON_AUTHOR_OPENS_OUTSIDE_WORKSPACE"',
        '"AUTHOR_ONLY"',
        "a non-author opens each export outside the workspace",
        id="export",
    ),
    pytest.param(
        '"EACH_MEMBER_EMAILS_OWN"',
        '"ONE_EMAIL_FOR_ALL"',
        "each member emails their own ratings",
        id="ratings",
    ),
    pytest.param(
        '"FILED_FROM_MEETING_LOG"',
        '"FROM_MEMORY"',
        "the group information form is filed from the meeting log",
        id="form",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = course_submission.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_rel_005_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.45: the gate exits non-zero when not all six members would present live."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"ALL_SIX_LIVE"', '"SOME_LIVE"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "all six members present live" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_rel_005_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.45: every rule of runs.course_submission fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_course_submission_gate_runs_in_ci() -> None:
    """F.45: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_submission_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.45: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
