# tests/test_int_004_run.py
"""INT-004 holds where the run executes (F.51): a breaking run is refused, an unread one too."""

import pytest

import snapshot_manifest_run as run
from snapshot_manifest import ROOT, SnapshotManifest, observe


def test_a_run_breaking_int_004_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run whose readers do not pin their versions is refused, naming the rule it broke."""
    broken = observe(ROOT).model_copy(update={"read_mode": "LATEST"})
    monkeypatch.setattr(run, "observe", lambda _root: broken)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "every reader pins its table with VERSION AS OF" in captured.out + captured.err


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("missing")])
def test_a_run_whose_snapshot_manifest_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """A run that cannot read its declaration is refused rather than waved through."""

    def unreadable(_root: object) -> SnapshotManifest:
        raise failure

    monkeypatch.setattr(run, "observe", unreadable)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "manifest_unobserved" in captured.out + captured.err
