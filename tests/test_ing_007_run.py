# tests/test_ing_007_run.py
"""ING-007 holds where the run executes (B.63): a breaking run is refused, an unread one too."""

import pytest

import storage_layout_run as run
from storage_layout import ROOT, StorageLayoutCheck, observe


def test_a_run_breaking_ing_007_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run whose arrival trigger watches another path is refused, naming the rule it broke."""
    broken = observe(ROOT).model_copy(update={"watched": "landing/elsewhere"})
    monkeypatch.setattr(run, "observe", lambda _root: broken)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    said = captured.out + captured.err
    assert "the arrival trigger watches landing/elsewhere, not landing" in said, said


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("missing")])
def test_a_run_whose_storage_layout_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """A run that cannot read its declaration is refused rather than waved through."""

    def unreadable(_root: object) -> StorageLayoutCheck:
        raise failure

    monkeypatch.setattr(run, "observe", unreadable)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "layout_unobserved" in captured.out + captured.err
