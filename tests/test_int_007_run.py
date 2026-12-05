# tests/test_int_007_run.py
"""INT-007 holds where the run executes (F.46): a breaking run is refused, an unread one too."""

import pytest

import identity_smoke_run as run
from identity_smoke import ROOT, IdentityProof, observe


def test_a_run_breaking_int_007_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run whose identity declares no probe is refused, naming the rule it broke."""
    observed = observe(ROOT)
    emptied = observed.identities[0].model_copy(update={"probes": ()})
    broken = observed.model_copy(update={"identities": (emptied, *observed.identities[1:])})
    monkeypatch.setattr(run, "observe", lambda _root: broken)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "declares no probe" in captured.out + captured.err


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("missing")])
def test_a_run_whose_identity_smoke_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """A run that cannot read its declaration is refused rather than waved through."""

    def unreadable(_root: object) -> IdentityProof:
        raise failure

    monkeypatch.setattr(run, "observe", unreadable)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "identities_unobserved" in captured.out + captured.err
