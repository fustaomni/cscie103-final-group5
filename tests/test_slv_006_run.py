# tests/test_slv_006_run.py
"""SLV-006 holds where the run executes (B.65): a breaking run is refused, an unread one too."""

import pytest

import stream_offsets_run as run
from stream_offsets import ROOT, StreamOffsets, observe


def test_a_run_breaking_slv_006_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run whose streams leave availableNow is refused, naming the rule it broke."""
    broken = observe(ROOT).model_copy(update={"trigger": "PROCESSING_TIME"})
    monkeypatch.setattr(run, "observe", lambda _root: broken)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "each stream runs with trigger availableNow" in captured.out + captured.err


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("missing")])
def test_a_run_whose_stream_offsets_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """A run that cannot read its declaration is refused rather than waved through."""

    def unreadable(_root: object) -> StreamOffsets:
        raise failure

    monkeypatch.setattr(run, "observe", unreadable)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "offsets_unobserved" in captured.out + captured.err
