# tests/test_sec_010_run.py
"""SEC-010 holds where the run executes (D.41): a breaking run is refused, an unread one too."""

import pytest

import filter_replacement_run as run
from filter_replacement import ROOT, FilterReplacementCheck, observe


def test_a_run_breaking_sec_010_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run whose replaced filter lost its grants is refused, naming the rule it broke."""
    broken = observe(ROOT).model_copy(update={"grants_reapplied": False})
    monkeypatch.setattr(run, "observe", lambda _root: broken)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "grants were not re-applied" in captured.out + captured.err


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("missing")])
def test_a_run_whose_filter_replacement_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """A run that cannot read its record is refused rather than waved through."""

    def unreadable(_root: object) -> FilterReplacementCheck:
        raise failure

    monkeypatch.setattr(run, "observe", unreadable)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "filters_unobserved" in captured.out + captured.err
