# tests/test_parity_gate.py
"""While any sibling ledger entry is open, only a port may land (D.380, G6).

plan:parity reached zero open, and nothing kept it there: a sibling capability recorded in a
ledger, or a port step reverted, would reopen it silently while feature work went on. So a CI
gate judges the branch's ledgers and plan against what has merged on origin/develop. A branch
passes when nothing is open, or when its Plan-Step trailers name the step that settles at least
one open entry, so a port is never refused for the gap it closes. A project that declares no
siblings passes without reading anything. These inject the parity evidence and the branch's
named steps, so they need neither git nor GitHub.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import parity_gate
from command_outcome import CommandOutcome
from plan_parity import ParityEntry, ParityEvidence


def _entry(entry: str, step: str | None, upstream: str, decision: str | None = None) -> ParityEntry:
    shape = {"id": entry, "name": entry.lower(), "step": step, "upstream": upstream}
    return ParityEntry.model_validate({**shape, "decision_state": decision})


PORTED = _entry("DS.1", "done", "ported:D.1")
OPEN = _entry("DS.2", "ready", "ported:D.2")
DECLINED = _entry("DS.3", None, "declined:X.1", decision="declined")
UNPLANNED = _entry("DS.4", None, "pending")


def _hub(tmp_path: Path) -> Path:
    """A project that declares siblings, as the hub does."""
    (tmp_path / "contracts").mkdir()
    (tmp_path / "contracts" / "siblings.toml").write_text("", encoding="utf-8")
    return tmp_path


def _gate(
    root: Path,
    capsys: pytest.CaptureFixture[str],
    entries: tuple[ParityEntry, ...],
    named: tuple[str, ...],
) -> tuple[int, CommandOutcome]:
    parity = ParityEvidence(ref="origin/develop", entries=entries)
    code = parity_gate.main([], root=root, read=lambda _root: (parity, named))
    return code, CommandOutcome.model_validate_json(capsys.readouterr().out)


def test_a_branch_at_parity_passes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Every entry done or declined: nothing to keep closed, so any branch may land."""
    code, outcome = _gate(_hub(tmp_path), capsys, (PORTED, DECLINED), ())
    assert code == 0, outcome
    assert outcome.code == "parity_holds", outcome


def test_an_open_entry_refuses_a_branch_that_ports_none_of_them(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Feature work waits while a sibling capability is open, and the refusal names it."""
    code, outcome = _gate(_hub(tmp_path), capsys, (PORTED, OPEN), ("D.9",))
    assert code == 2, outcome
    assert "ERR_PARITY_GATE_OPEN" in outcome.message, outcome
    assert "DS.2" in outcome.message, outcome


def test_a_branch_naming_an_open_entrys_step_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The port itself must land, or parity could never close: its Plan-Step names the entry."""
    code, outcome = _gate(_hub(tmp_path), capsys, (PORTED, OPEN), ("D.2",))
    assert code == 0, outcome
    assert outcome.code == "port_in_flight", outcome


def test_an_entry_never_planned_refuses_every_branch(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An entry with no step yet has nothing a branch could name, so its port must be planned."""
    code, outcome = _gate(_hub(tmp_path), capsys, (OPEN, UNPLANNED), ("D.2",))
    assert code == 2, outcome
    assert "DS.4" in outcome.message, outcome


def _never(_root: Path) -> tuple[ParityEvidence, tuple[str, ...]]:
    raise AssertionError("a project without siblings has nothing to read")


def test_a_project_without_siblings_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every project generated from the template runs this gate and declares no siblings."""
    code = parity_gate.main([], root=tmp_path, read=_never)
    outcome = CommandOutcome.model_validate_json(capsys.readouterr().out)
    assert code == 0, outcome
    assert outcome.code == "no_siblings", outcome
