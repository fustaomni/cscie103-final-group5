# tests/test_definition_of_done_gate.py
"""The definition of done is gated (F.116, GOV-003).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. The plan's steps reach the gate through steps_on, its observation seam,
so a proof hands the real policy a step that breaks GOV-003.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import definition_of_done
from check_all import GATES, selected
from definition_of_done import ROLES, EvidencedEntry, OwnedStep

GATE = ("scripts/definition_of_done.py",)
DECLARED = (
    "roles = [\n"
    '  { id = "data-engineer-platform", title = "platform" },\n'
    '  { id = "data-engineer-ingestion", title = "ingestion" },\n'
    "]\n"
)
MISSING = DECLARED.replace(', title = "ingestion"', "")
WRONG = DECLARED.replace('id = "data-engineer-platform"', "id = 1")
EVIDENCED = (EvidencedEntry(entry="tests/test_x.py::test_y", evidenced=True),)


def _step(owner: str, backup: str) -> OwnedStep:
    return OwnedStep(id="F.1", owner=owner, backup=backup, done=True, entries=EVIDENCED)


KEPT = _step("data-engineer-platform", "data-engineer-ingestion")


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / ROLES).write_text(declared, encoding="utf-8")
    return root


def _gated(
    root: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    step: OwnedStep,
) -> tuple[int, str]:
    monkeypatch.setattr(definition_of_done, "steps_on", lambda _root: (step,))
    code = definition_of_done.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_gov_003_is_refused_by_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """F.116: the gate exits non-zero when a done step names its owner as its own backup."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys, monkeypatch, KEPT)
    assert code == 0, said
    broken = _step("data-engineer-platform", "data-engineer-platform")
    code, said = _gated(_repo(tmp_path / "broken", DECLARED), capsys, monkeypatch, broken)
    assert code != 0, said
    assert "as its own backup" in said, said


def test_the_definition_of_done_gate_runs_in_ci() -> None:
    """F.116: wired, not just written: one gate, selected by CI in either toolchain."""
    gates = [spec for spec in GATES if spec.command[-1:] == GATE]
    assert len(gates) == 1, GATES
    (gate,) = gates
    assert gate.runs_in_ci, gate
    for toolchain in ("nix", "mise"):
        ran = selected(GATES, hooks=False, ci=True, toolchain=toolchain)
        assert gate in ran, (toolchain, [spec.name for spec in ran])


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="absent"),
        pytest.param("roles = [\\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_roles_file_fails_closed(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    text: str | None,
) -> None:
    """F.116: a roles file that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys, monkeypatch, KEPT)
    assert code != 0, said
    assert ROLES in said, said


def test_a_title_naming_its_due_date_still_names_its_owner_and_backup() -> None:
    """F.116: the plan's '(owner X, backup Y, due D)' form is read, not refused as unowned."""
    title = "Step (owner data-engineer-platform, backup data-engineer-ingestion, due Sat Nov 28)"
    found = definition_of_done.OWNERSHIP.search(title)
    assert found is not None, title
    assert found.groups() == ("data-engineer-platform", "data-engineer-ingestion"), found
