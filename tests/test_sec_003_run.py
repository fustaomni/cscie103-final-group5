# tests/test_sec_003_run.py
"""SEC-003 holds where the run executes (D.34): a breaking run is refused, an unread one too."""

import pytest

import first_publication_run as run
from first_publication import ROOT, FirstPublication, observe


def test_a_run_breaking_sec_003_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run whose probes read rows after the grant is refused, naming the rule it broke."""
    broken = observe(ROOT).model_copy(update={"probe_rows_after_grant": 5})
    monkeypatch.setattr(run, "observe", lambda _root: broken)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "both probe principals must read 0 rows" in captured.out + captured.err


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("missing")])
def test_a_run_whose_first_publication_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """A run that cannot read its declaration is refused rather than waved through."""

    def unreadable(_root: object) -> FirstPublication:
        raise failure

    monkeypatch.setattr(run, "observe", unreadable)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "publication_unobserved" in captured.out + captured.err
