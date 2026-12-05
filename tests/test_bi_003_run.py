# tests/test_bi_003_run.py
"""BI-003 holds where the run executes (D.43): a breaking run is refused, an unread one too."""

import pytest

import dashboard_publish_run as run
from dashboard_publish import ROOT, DashboardPublishCheck, observe


def test_a_run_breaking_bi_003_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run whose viewers' cache outlives a day is refused, naming the rule it broke."""
    broken = observe(ROOT).model_copy(update={"cache_hours": 48})
    monkeypatch.setattr(run, "observe", lambda _root: broken)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "hours old, not at most 24" in captured.out + captured.err


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("missing")])
def test_a_run_whose_dashboard_publish_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """A run that cannot read its declaration is refused rather than waved through."""

    def unreadable(_root: object) -> DashboardPublishCheck:
        raise failure

    monkeypatch.setattr(run, "observe", unreadable)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "viewers_unobserved" in captured.out + captured.err
