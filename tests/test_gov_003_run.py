# tests/test_gov_003_run.py
"""GOV-003 holds where the run executes (F.49): a breaking run is refused, an unread one too."""

import pytest

import definition_of_done_run as run
from definition_of_done import DefinitionOfDone, EvidencedEntry, OwnedStep

PROOF = '{"kind": "proof", "test": "tests/test_gov_003_run.py::test_a_breach"}'


def _twinned() -> DefinitionOfDone:
    """A done step whose owner is also its backup: the one breach GOV-003 must refuse."""
    step = OwnedStep(
        id="F.49",
        owner="data-engineer-platform",
        backup="data-engineer-platform",
        done=True,
        entries=(EvidencedEntry(entry=PROOF, evidenced=True),),
    )
    return DefinitionOfDone(roles=("data-engineer-platform", "data-architect"), steps=(step,))


def test_a_run_breaking_gov_003_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run whose done step names its owner as its backup is refused, naming the rule."""
    broken = _twinned()
    monkeypatch.setattr(run, "observe", lambda _root: broken)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "as its own backup" in captured.out + captured.err


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("missing")])
def test_a_run_whose_definition_of_done_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """A run that cannot read its plan or roles is refused rather than waved through."""

    def unreadable(_root: object) -> DefinitionOfDone:
        raise failure

    monkeypatch.setattr(run, "observe", unreadable)
    assert run.main("dev") != 0
    captured = capsys.readouterr()
    assert "done_unobserved" in captured.out + captured.err
