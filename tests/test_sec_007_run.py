# tests/test_sec_007_run.py
"""SEC-007 holds where the run executes (D.38): a breaking run is refused, an unread one too."""

import pytest

import security_rubric_run as run
from security_rubric import ROOT, SecurityRubricCheck, observe


def test_a_run_breaking_sec_007_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run granting groups other than those tested is refused, naming the rule it broke."""
    broken = observe(ROOT).model_copy(update={"grantees": ["nobody"]})
    monkeypatch.setattr(run, "observe", lambda _root: broken)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "the grantees are not the groups whose membership" in captured.out + captured.err


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("missing")])
def test_a_run_whose_security_rubric_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """A run that cannot read its rubric is refused rather than waved through."""

    def unreadable(_root: object) -> SecurityRubricCheck:
        raise failure

    monkeypatch.setattr(run, "observe", unreadable)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "rubric_unobserved" in captured.out + captured.err
