# tests/test_plan_ownership_admission.py
"""F.252: the plan writers refuse an ownership clause the definition-of-done gate cannot read."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

import plan_edit

BURIED = "x (ported from D.790; owner data-engineer-platform, backup data-engineer-ingestion)"


def test_a_title_with_no_ownership_clause_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """plan:amend refuses F.250's old title, whose clause sat inside another parenthesis."""
    for relative in (plan_edit.PLAN, plan_edit.ROLES):
        (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(plan_edit.ROOT / relative, tmp_path / relative)
    before = (tmp_path / plan_edit.PLAN).read_bytes()
    spec = tmp_path / "amend.toml"
    spec.write_text(f'id = "F.250"\n\n[set]\ntitle = "{BURIED}"\n', encoding="utf-8")
    code = plan_edit.amend([str(spec)], root=tmp_path)
    assert code != 0
    assert "ownership_unreadable" in capsys.readouterr().out
    assert (tmp_path / plan_edit.PLAN).read_bytes() == before


def test_a_backup_that_is_the_owner_is_refused() -> None:
    """A clause naming one role twice is refused, as the done gate refuses it."""
    title = "x (owner data-engineer-platform, backup data-engineer-platform)"
    why = plan_edit._unowned(title, plan_edit.ROOT)
    assert why is not None
    assert "own backup" in why


def test_a_well_owned_title_is_admitted() -> None:
    """Two different declared roles in the gate's clause pass; an undeclared one does not."""
    good = "x (owner data-engineer-platform, backup data-engineer-ingestion)"
    assert plan_edit._unowned(good, plan_edit.ROOT) is None
    stranger = "x (owner data-engineer-platform, backup release-manager)"
    assert plan_edit._unowned(stranger, plan_edit.ROOT) is not None
