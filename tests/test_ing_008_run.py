# tests/test_ing_008_run.py
"""ING-008 holds where the run executes (B.55): a breaking run is refused, an unread one too."""

import pytest

import admission_completeness_run as run
from admission_completeness import ROOT, AdmissionCompleteness, observe


def test_a_run_breaking_ing_008_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run that would force a publish after a crash is refused, naming the rule it broke."""
    broken = observe(ROOT).model_copy(update={"forced_publish": "ALLOWED"})
    monkeypatch.setattr(run, "observe", lambda _root: broken)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "a forced publish after a crash is rejected" in captured.out + captured.err


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("missing")])
def test_a_run_whose_admission_completeness_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """A run that cannot read its declaration is refused rather than waved through."""

    def unreadable(_root: object) -> AdmissionCompleteness:
        raise failure

    monkeypatch.setattr(run, "observe", unreadable)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "admission_unobserved" in captured.out + captured.err
