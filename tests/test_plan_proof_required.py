# tests/test_plan_proof_required.py
"""Every planned step declares at least one proof, and the proof-less past is a baseline that
only shrinks (D.266, ported from cs1090a-recsys's plan:audit, RS.13).

A task existing, a file existing, a pull request merged: each shows an artefact, and none shows
that a rule refuses anything. recsys found thirty-eight steps that claimed to refuse something
and were proved only that way. plan:add refuses a new step with no proof, plan:amend refuses
removing a step's last proof, and plan:trace refuses a proof-less step outside the baseline,
which never gains an id and loses one as soon as its step declares a proof.

Each proof works on a copy of the committed fixture plan, whose three steps declare no proof.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import plan_files
import plan_proofs
from plan_edit import add, amend

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "plan"
FILES = ("context/plan.toml", "context/plan-ids.toml", "context/plan-trace.toml")
PROOF = "tests/test_plan_proof_required.py::test_the_baseline_only_shrinks"
UNPROVEN = ("D.12", "D.22", "D.32")

ADD = """[[steps]]
id = "D.99"
title = "A step that names a task and no proof"
thread = "D"
done_when = [{ kind = "task", name = "plan:add" }]

[trace]
source = "SESSION"
ref = "2026-11-02 probe"
text = "a step added by the proof"
"""

PROVEN = f"""id = "D.32"

[set]
done_when = [{{ kind = "proof", test = "{PROOF}" }}]
"""

UNPROVED_AGAIN = """id = "D.32"

[set]
done_when = [{ kind = "task", name = "deps:add" }]
"""


def _copy(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    for relative in FILES:
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(FIXTURE / relative, root / relative)
    return root


def _bytes(root: Path) -> dict[str, bytes]:
    return {relative: (root / relative).read_bytes() for relative in FILES}


def _spec(tmp_path: Path, name: str, text: str) -> str:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def _outcome(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    return dict(json.loads(capsys.readouterr().out))


def test_a_step_without_a_proof_is_refused_by_plan_add(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Refused as data before any write, and before plan:add reaches origin at all."""
    root = _copy(tmp_path)
    before = _bytes(root)
    assert add([_spec(tmp_path, "add.toml", ADD)], root=root) == 2
    outcome = _outcome(capsys)
    assert outcome["code"] == "proof_missing", outcome
    assert "D.99" in str(outcome["message"])
    assert _bytes(root) == before


def test_an_amend_removing_the_last_proof_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A step given a proof keeps one: an amend leaving none is refused and writes nothing."""
    root = _copy(tmp_path)
    assert amend([_spec(tmp_path, "proven.toml", PROVEN)], root=root) == 0
    capsys.readouterr()
    before = _bytes(root)
    assert amend([_spec(tmp_path, "again.toml", UNPROVED_AGAIN)], root=root) == 2
    assert _outcome(capsys)["code"] == "last_proof_removed"
    assert _bytes(root) == before


def test_plan_trace_refuses_a_path_only_step_outside_the_baseline(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every proof-less step is named until the baseline holds it, and then the plan agrees."""
    root = _copy(tmp_path)
    assert plan_files.main(root=root) == 2
    found = _outcome(capsys)["data"]
    assert isinstance(found, dict), found
    named = [gap for gap in found["disagreements"] if "declares no proof" in gap]
    assert named == [f"{step} declares no proof in done_when" for step in UNPROVEN]
    (root / plan_proofs.BASELINE).write_text(plan_proofs.baseline_text(UNPROVEN), encoding="utf-8")
    assert plan_files.main(root=root) == 0


def test_the_baseline_only_shrinks(tmp_path: Path) -> None:
    """An id the previous baseline did not hold never joins it."""
    plan, _, _ = plan_files.load(_copy(tmp_path))
    held = frozenset(UNPROVEN)
    grown = plan_proofs.proof_gaps(plan, held, previous=frozenset({"D.12", "D.22"}))
    assert grown == ["D.32 joined the proof baseline, which only shrinks"]
    assert plan_proofs.proof_gaps(plan, held, previous=held) == []


def test_a_baseline_entry_for_a_proven_step_is_refused(tmp_path: Path) -> None:
    """Proving a step and leaving the baseline are one change."""
    root = _copy(tmp_path)
    assert amend([_spec(tmp_path, "proven.toml", PROVEN)], root=root) == 0
    plan, _, _ = plan_files.load(root)
    gaps = plan_proofs.proof_gaps(plan, frozenset(UNPROVEN), previous=None)
    assert gaps == ["D.32 declares a proof, so it leaves the proof baseline"]
