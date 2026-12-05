# tests/test_ing_004_run.py
"""ING-004 holds where the run executes (B.50): a breaking run is refused, an unread one too."""

import pytest

import record_identity_run as run
from record_identity import ROOT, RecordIdentity, observe


def test_a_run_breaking_ing_004_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run that recomputes record ids downstream is refused, naming the rule it broke."""
    broken = observe(ROOT).model_copy(update={"recomputed_downstream": True})
    monkeypatch.setattr(run, "observe", lambda _root: broken)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "the record id is never recomputed downstream" in captured.out + captured.err


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("missing")])
def test_a_run_whose_record_identity_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """A run that cannot read its declaration is refused rather than waved through."""

    def unreadable(_root: object) -> RecordIdentity:
        raise failure

    monkeypatch.setattr(run, "observe", unreadable)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "records_unobserved" in captured.out + captured.err
