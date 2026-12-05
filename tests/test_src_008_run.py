# tests/test_src_008_run.py
"""Every material join keeps its declared cardinality where the run executes (C.29, SRC-008 RUN).

THE RUNTIME CHECK ITSELF IS DRIVEN: each proof calls main() and reads both its exit code,
which stops the run, and the reason it announced.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import material_joins_run
from material_joins import MaterialJoin, observe

ROOT = Path(__file__).resolve().parent.parent


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = material_joins_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_src_008_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """C.29: the committed joins hold; a join of an undeclared type stops the run."""
    code, said = _ran(capsys)
    assert code == 0, said
    outer = MaterialJoin(
        name="prices",
        type="outer",
        unmatched="retain",
        row_count="preserved",
        unmatched_limit=0,
        grain=["county", "datetime"],
    )
    broken = observe(ROOT).model_copy(update={"joins": [outer]})
    monkeypatch.setattr(material_joins_run, "observe", lambda root: broken)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "prices declares an outer join, not left or inner" in said, said


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_run_whose_material_joins_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """C.29: a join declaration the run cannot read is refused, never passed."""

    def unreadable(root: Path) -> object:
        raise failure

    monkeypatch.setattr(material_joins_run, "observe", unreadable)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "cannot be observed" in said, said
