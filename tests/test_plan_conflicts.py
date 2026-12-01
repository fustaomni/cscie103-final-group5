"""Plan-file conflicts are resolved as data during a rebase or a merge (D.129).

Two branches that each add a step append to the end of the same three files, so a merge
conflicts in all of them. The resolver reads the base, ours and theirs from the index, unions
what each side appended, refuses an id issued twice or an entry edited on both sides, and
validates the three files together before anything is staged.
"""

from __future__ import annotations

import importlib
import importlib.util
import subprocess
import tomllib
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from plan_edit import add, amend, retire
from plan_init import write_day_one

IDENTITY = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
FILES = ("context/plan.toml", "context/plan-ids.toml", "context/plan-trace.toml")


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *IDENTITY, *args], cwd=cwd, capture_output=True, text=True, check=check
    )


def _subject() -> ModuleType:
    assert importlib.util.find_spec("plan_conflicts") is not None, "no plan-conflict resolver"
    return importlib.import_module("plan_conflicts")


def _repo(tmp_path: Path) -> Path:
    """A day-one plan on develop, committed, with a branch theirs at the same commit."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "--quiet", "-b", "develop")
    write_day_one(repo)
    _git(repo, "add", "context")
    _git(repo, "commit", "--quiet", "-m", "day one")
    _git(repo, "branch", "theirs")
    return repo


def _add(repo: Path, tmp_path: Path, step: str, title: str, ref: str) -> None:
    spec = tmp_path / f"add-{ref}.toml"
    spec.write_text(
        "[[steps]]\n"
        f'id = "{step}"\n'
        f'title = "{title}"\n'
        'thread = "A"\n'
        'done_when = [ { kind = "proof", test = "tests/t.py::test_probe" } ]\n\n'
        "[trace]\n"
        'source = "TEMPLATE"\n'
        f'ref = "{ref}"\n'
        f'text = "{title}"\n',
        encoding="utf-8",
    )
    assert add([str(spec)], root=repo) == 0, spec.read_text(encoding="utf-8")


def _amend(repo: Path, tmp_path: Path, title: str, ref: str) -> None:
    spec = tmp_path / f"amend-{ref}.toml"
    spec.write_text(f'id = "A.1"\n\n[set]\ntitle = "{title}"\n', encoding="utf-8")
    assert amend([str(spec)], root=repo) == 0, spec.read_text(encoding="utf-8")


def _commit(repo: Path, message: str) -> None:
    _git(repo, "add", "context")
    _git(repo, "commit", "--quiet", "-m", message)


def _diverge(repo: Path, tmp_path: Path, ours: tuple[str, str], theirs: tuple[str, str]) -> None:
    """Two clones start from day one; each issues its id unaware of the other (D.162).

    One clone reserves every id it issues and sees every id its refs hold, so one id is
    issued twice only by two clones that have not yet fetched each other's work.
    """
    other = tmp_path / "other"
    _git(tmp_path, "clone", "--quiet", "--branch", "theirs", str(repo), str(other))
    # THEIRS COMMITS FIRST, UNPUSHED: neither side can yet read the other's id.
    _add(other, tmp_path, theirs[0], theirs[1], "theirs")
    _commit(other, "theirs")
    _add(repo, tmp_path, ours[0], ours[1], "ours")
    _commit(repo, "ours")
    _git(other, "push", "--quiet", "origin", "theirs")
    merged = _git(repo, "merge", "--no-ff", "--no-commit", "theirs", check=False)
    assert merged.returncode != 0, "the two additions were expected to conflict"


def _unmerged(repo: Path) -> set[str]:
    listed = _git(repo, "diff", "--name-only", "--diff-filter=U").stdout
    return set(listed.split())


def _retire(repo: Path, tmp_path: Path, step: str) -> None:
    spec = tmp_path / f"retire-{step}.toml"
    text = f'[[steps]]\nid = "{step}"\nreason = "retired on one side"\n'
    spec.write_text(text, encoding="utf-8")
    assert retire([str(spec)], root=repo) == 0, text


def _retitle(repo: Path, tmp_path: Path, step: str, title: str) -> None:
    spec = tmp_path / f"retitle-{step}.toml"
    text = f'id = "{step}"\n\n[set]\ntitle = "{title}"\n'
    spec.write_text(text, encoding="utf-8")
    assert amend([str(spec)], root=repo) == 0, text


def _retire_against(repo: Path, tmp_path: Path, ours: Callable[[], None]) -> None:
    """A.2 is in the base; ours acts on develop, retirer retires A.2, the merge stops."""
    _add(repo, tmp_path, "A.2", "kept in the base", "base")
    _commit(repo, "base")
    _git(repo, "branch", "retirer")
    ours()
    _commit(repo, "ours")
    _git(repo, "switch", "--quiet", "retirer")
    _retire(repo, tmp_path, "A.2")
    _commit(repo, "retire A.2")
    _git(repo, "switch", "--quiet", "develop")
    merged = _git(repo, "merge", "--no-ff", "--no-commit", "retirer", check=False)
    assert FILES[0] in _unmerged(repo), merged.stdout + merged.stderr


def _ids(repo: Path, table: str) -> list[str]:
    plan = tomllib.loads((repo / FILES[0]).read_text(encoding="utf-8"))
    return [str(entry["id"]) for entry in plan.get(table, [])]


def test_entries_appended_on_both_sides_are_unioned(tmp_path: Path) -> None:
    """A.2 from ours and A.3 from theirs both survive, and nothing is left unmerged."""
    repo = _repo(tmp_path)
    _diverge(repo, tmp_path, ("A.2", "ours step"), ("A.3", "theirs step"))
    subject = _subject()
    subject.resolve(repo)
    plan = (repo / FILES[0]).read_text(encoding="utf-8")
    issued = (repo / FILES[1]).read_text(encoding="utf-8")
    trace = (repo / FILES[2]).read_text(encoding="utf-8")
    for step in ("A.1", "A.2", "A.3"):
        assert f'id = "{step}"' in plan, plan
        assert f'id = "{step}"' in issued, issued
    assert 'ref = "ours"' in trace and 'ref = "theirs"' in trace, trace
    assert _unmerged(repo) == set(), _unmerged(repo)


def test_one_id_issued_on_both_sides_is_refused(tmp_path: Path) -> None:
    """Both sides issued A.2 with different titles: refused by name, nothing resolved."""
    repo = _repo(tmp_path)
    _diverge(repo, tmp_path, ("A.2", "ours meaning"), ("A.2", "theirs meaning"))
    subject = _subject()
    with pytest.raises(subject.PlanConflictError) as refused:
        subject.resolve(repo)
    assert "A.2" in str(refused.value), refused.value
    assert _unmerged(repo) == set(FILES), _unmerged(repo)


def test_one_entry_edited_on_both_sides_is_refused(tmp_path: Path) -> None:
    """Both sides retitled A.1 differently: refused by name, nothing resolved."""
    repo = _repo(tmp_path)
    _amend(repo, tmp_path, "ours retitled", "ours")
    _commit(repo, "ours")
    _git(repo, "switch", "--quiet", "theirs")
    _amend(repo, tmp_path, "theirs retitled", "theirs")
    _commit(repo, "theirs")
    _git(repo, "switch", "--quiet", "develop")
    merged = _git(repo, "merge", "--no-ff", "--no-commit", "theirs", check=False)
    assert merged.returncode != 0, "the two edits were expected to conflict"
    subject = _subject()
    with pytest.raises(subject.PlanConflictError) as refused:
        subject.resolve(repo)
    assert "A.1" in str(refused.value), refused.value
    assert FILES[0] in _unmerged(repo), _unmerged(repo)


def test_an_entry_removed_by_theirs_and_unchanged_by_ours_is_removed(tmp_path: Path) -> None:
    """A.2, removed by theirs and untouched by ours, is no step once resolved (D.474)."""
    repo = _repo(tmp_path)
    _retire_against(repo, tmp_path, lambda: _add(repo, tmp_path, "A.3", "ours step", "ours"))
    _subject().resolve(repo)
    steps = _ids(repo, "steps")
    assert "A.2" not in steps and "A.3" in steps, steps


def test_an_entry_removed_by_theirs_and_edited_by_ours_is_refused(tmp_path: Path) -> None:
    """A.2 retitled by ours and removed by theirs: refused as removed and edited (D.474)."""
    repo = _repo(tmp_path)
    _retire_against(repo, tmp_path, lambda: _retitle(repo, tmp_path, "A.2", "ours retitled"))
    subject = _subject()
    with pytest.raises(subject.PlanConflictError) as refused:
        subject.resolve(repo)
    message = str(refused.value)
    assert "A.2" in message and "removed" in message and "edited" in message, message
    assert FILES[0] in _unmerged(repo), _unmerged(repo)


def test_a_step_retired_on_one_side_merges_as_its_decision(tmp_path: Path) -> None:
    """A step theirs retired after the base merges as its decision alone (D.474)."""
    repo = _repo(tmp_path)
    _retire_against(repo, tmp_path, lambda: _add(repo, tmp_path, "A.3", "ours step", "ours"))
    _subject().resolve(repo)
    assert _ids(repo, "decisions").count("A.2") == 1, _ids(repo, "decisions")
    assert "A.2" not in _ids(repo, "steps"), _ids(repo, "steps")
    assert _unmerged(repo) == set(), _unmerged(repo)


def test_the_resolution_is_validated_before_it_is_staged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the plan's own validation refuses the union, nothing is written or staged."""
    repo = _repo(tmp_path)
    _diverge(repo, tmp_path, ("A.2", "ours step"), ("A.3", "theirs step"))
    subject = _subject()

    def refuse(documents: object) -> object:
        raise ValueError("the plan's own validation refused the union")

    monkeypatch.setattr(subject, "_validated", refuse)
    with pytest.raises(subject.PlanConflictError):
        subject.resolve(repo)
    assert _unmerged(repo) == set(FILES), _unmerged(repo)


def _spine(subject: ModuleType) -> None:
    assert hasattr(subject, "run"), "plan:resolve has no entry point on the spine"


def _conflict_elsewhere(repo: Path) -> None:
    """develop and theirs each add other.txt differently; no plan file changes."""
    for branch, text in (("theirs", "theirs\n"), ("develop", "ours\n")):
        _git(repo, "switch", "--quiet", branch)
        (repo / "other.txt").write_text(text, encoding="utf-8")
        _git(repo, "add", "other.txt")
        _git(repo, "commit", "--quiet", "-m", branch)
    merged = _git(repo, "merge", "--no-ff", "--no-commit", "theirs", check=False)
    assert merged.returncode != 0, "other.txt was expected to conflict"


def test_no_operation_is_refused_by_its_coded_rule(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With no merge or rebase in progress, the policy refuses by its code."""
    repo = _repo(tmp_path)
    subject = _subject()
    _spine(subject)
    assert subject.run(repo) != 0
    assert "ERR_PLAN_RESOLVE_NO_OPERATION" in capsys.readouterr().out


def test_no_plan_file_in_conflict_is_refused_by_its_coded_rule(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A merge stopped on another file only: the policy refuses by its code."""
    repo = _repo(tmp_path)
    _conflict_elsewhere(repo)
    subject = _subject()
    _spine(subject)
    assert subject.run(repo) != 0
    assert "ERR_PLAN_RESOLVE_NOTHING_CONFLICTED" in capsys.readouterr().out


def test_a_conflicted_merge_is_resolved_on_the_spine(tmp_path: Path) -> None:
    """The union fixture, run through the spine: resolved, and nothing left unmerged."""
    repo = _repo(tmp_path)
    _diverge(repo, tmp_path, ("A.2", "ours step"), ("A.3", "theirs step"))
    subject = _subject()
    _spine(subject)
    assert subject.run(repo) == 0
    assert _unmerged(repo) == set(), _unmerged(repo)


def test_plan_resolve_is_a_declared_task() -> None:
    """The resolver is reached as mise run run plan:resolve, never by its script's path (D.441)."""
    config = Path(__file__).resolve().parent.parent / "mise.toml"
    tasks = tomllib.loads(config.read_text(encoding="utf-8")).get("tasks", {})
    declared = tasks.get("plan:resolve", {}).get("run")
    assert declared == "uv run --no-sync python scripts/plan_conflicts.py", declared


def test_an_argument_is_refused_naming_no_task(capsys: pytest.CaptureFixture[str]) -> None:
    """An argument is refused, and the refusal names no task this repository does not declare."""
    subject = _subject()
    assert subject.main(["unexpected"]) != 0
    assert "mise run run" not in capsys.readouterr().out
