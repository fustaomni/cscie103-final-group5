# tests/test_int_005_run.py
"""INT-005 holds where the run executes (F.52): a breaking run is refused, an unread one too."""

import pytest

import availability_cutoffs_run as run
from availability_cutoffs import ROOT, AvailabilityCutoffs, observe


def test_a_run_breaking_int_005_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run whose cutoff is set by file arrival time is refused, naming the rule."""
    broken = observe(ROOT).model_copy(update={"arrival_time": "FILE_ARRIVAL"})
    monkeypatch.setattr(run, "observe", lambda _root: broken)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "file arrival time never sets a cutoff" in captured.out + captured.err


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("missing")])
def test_a_run_whose_availability_cutoffs_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """A run that cannot read its cutoffs is refused rather than waved through."""

    def unreadable(_root: object) -> AvailabilityCutoffs:
        raise failure

    monkeypatch.setattr(run, "observe", unreadable)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "cutoffs_unobserved" in captured.out + captured.err
