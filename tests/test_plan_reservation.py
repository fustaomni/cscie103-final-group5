# tests/test_plan_reservation.py
"""Plan ids are reserved across worktrees, and every plan write is serialized (D.162).

plan:add read the three plan files, built the new entries and wrote each file in turn. Two
worktrees of one clone each saw only their own ledger, so both could issue one id; two adds
in one checkout could both read before either wrote, and the later write dropped a step; a
file changed after the read was overwritten unseen; and a write failing part-way left the
three files disagreeing. A reservation lives in the clone's common directory, each write
runs under one lock, checks the files are what it read, and replaces all three or none.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest
from tomlkit.toml_document import TOMLDocument

import plan_edit
from command_outcome import CommandOutcome
from plan_edit import _validated, add

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "plan"
FILES = ("context/plan.toml", "context/plan-ids.toml", "context/plan-trace.toml")
IDENTITY = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]

SPEC = """
[[steps]]
id = "D.99"
title = "A probe step proves the writer"
thread = "D"
depends_on = ["D.22"]
done_when = [{ kind = "proof", test = "tests/t.py::test_probe" }]

[trace]
source = "SESSION"
ref = "2026-11-15 probe"
text = "a probe step added by the test"
"""


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *IDENTITY, *args], cwd=cwd, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _local(tmp_path: Path) -> Path:
    """The fixture plan committed on develop, in a clone with no origin."""
    root = tmp_path / "work"
    for relative in FILES:
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(FIXTURE / relative, root / relative)
    _git(root, "init", "--quiet", "-b", "develop")
    _git(root, "add", "--", *FILES)
    _git(root, "commit", "--quiet", "-m", "plan")
    return root


def _spec(tmp_path: Path, step: str) -> str:
    spec = tmp_path / f"{step}.toml"
    spec.write_text(SPEC.replace('"D.99"', f'"{step}"'), encoding="utf-8")
    return str(spec)


def _bytes(root: Path) -> dict[str, bytes]:
    return {relative: (root / relative).read_bytes() for relative in FILES}


def test_two_worktrees_never_issue_the_same_id(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """One clone, two worktrees: the id the first issues is reserved against the second."""
    root = _local(tmp_path)
    other = tmp_path / "other"
    _git(root, "worktree", "add", "--quiet", "-b", "feature/other", str(other))
    assert add([_spec(tmp_path, "D.99")], root=root) == 0
    capsys.readouterr()
    before = _bytes(other)
    assert add([_spec(tmp_path, "D.99")], root=other) == 2
    outcome = CommandOutcome.model_validate_json(capsys.readouterr().out)
    assert outcome.code == "id_reserved", outcome
    assert _bytes(other) == before


def test_concurrent_plan_adds_lose_no_step(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two adds in one checkout, each slowed between read and write: both steps survive."""
    root = _local(tmp_path)

    def slowed(documents: dict[Path, TOMLDocument]) -> dict[Path, str]:
        time.sleep(0.5)
        return _validated(documents)

    monkeypatch.setattr(plan_edit, "_validated", slowed)
    codes: list[int] = []

    def run(step: str) -> None:
        codes.append(add([_spec(tmp_path, step)], root=root))

    threads = [threading.Thread(target=run, args=(step,)) for step in ("D.977", "D.978")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert codes == [0, 0], codes
    ids = (root / FILES[1]).read_text(encoding="utf-8")
    assert '"D.977"' in ids and '"D.978"' in ids, ids


def test_a_plan_file_changed_since_it_was_read_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A write another process made after the read is kept, and this add is refused."""
    root = _local(tmp_path)
    plan = root / FILES[0]

    def changed_meanwhile(documents: dict[Path, TOMLDocument]) -> dict[Path, str]:
        plan.write_text(plan.read_text(encoding="utf-8") + "# meanwhile\n", encoding="utf-8")
        return _validated(documents)

    monkeypatch.setattr(plan_edit, "_validated", changed_meanwhile)
    assert add([_spec(tmp_path, "D.99")], root=root) == 2
    outcome = CommandOutcome.model_validate_json(capsys.readouterr().out)
    assert outcome.code == "plan_changed", outcome
    assert plan.read_text(encoding="utf-8").endswith("# meanwhile\n")


def test_a_failed_write_leaves_the_three_files_agreeing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The ledger's replace fails after the plan's: no file changes, and the failure is data."""
    root = _local(tmp_path)
    before = _bytes(root)
    replace = os.replace
    attempted: list[str] = []

    def failing(source: str | Path, target: str | Path) -> None:
        attempted.append(Path(target).name)
        if Path(target).name == "plan-ids.toml":
            raise OSError("disk full")
        replace(source, target)

    monkeypatch.setattr(os, "replace", failing)
    code = add([_spec(tmp_path, "D.99")], root=root)
    monkeypatch.undo()
    assert "plan-ids.toml" in attempted, attempted
    assert code == 2
    outcome = CommandOutcome.model_validate_json(capsys.readouterr().out)
    assert outcome.code == "write_failed", outcome
    assert _bytes(root) == before
