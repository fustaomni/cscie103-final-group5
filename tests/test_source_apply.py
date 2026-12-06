# tests/test_source_apply.py
"""source:apply: source is created and edited from a declarative spec, all or nothing (D.25).

Every edit in this repository was a program written into a terminal, each with its own
anchor counts, line rules and write. A spec is data: a fixed task validates it, judges it by
policy, and applies it all or nothing, so no edit logic is invented at execution time again.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

import spine
from gitenv import git
from source_apply import ENTRYPOINT, POLICY, ApplyRequest, main


def _repo(tmp_path: Path, files: dict[str, str]) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    return repo


def _op(op: str, path: str, **fields: str) -> str:
    lines = ["[[operations]]", f'op = "{op}"', f'path = "{path}"']
    lines += [f"{key} = {json.dumps(value)}" for key, value in fields.items()]
    return "\n".join(lines) + "\n"


def _spec(*ops: str, version: str = "v1") -> str:
    return f'contract = "source-apply/{version}"\n\n' + "\n".join(ops)


def _apply(tmp_path: Path, repo: Path, *ops: str, version: str = "v1") -> int:
    spec = tmp_path / "spec.toml"
    spec.write_text(_spec(*ops, version=version), encoding="utf-8")
    return main([str(spec)], root=repo)


def _message(capsys: pytest.CaptureFixture[str]) -> str:
    return str(json.loads(capsys.readouterr().out)["message"])


def test_a_spec_with_one_failing_file_writes_nothing(tmp_path: Path) -> None:
    """All or nothing: the create is valid, the replace is not, so neither file changes."""
    repo = _repo(tmp_path, {"pkg/old.py": "z = 2\n"})
    created = _op("create", "pkg/new.py", content="x = 1\n")
    broken = _op("replace", "pkg/old.py", anchor="absent", replacement="y = 3")
    assert _apply(tmp_path, repo, created, broken) == 2
    assert not (repo / "pkg" / "new.py").exists()
    assert (repo / "pkg" / "old.py").read_text(encoding="utf-8") == "z = 2\n"


def test_a_create_and_a_replace_apply_and_read_back(tmp_path: Path) -> None:
    repo = _repo(tmp_path, {"pkg/old.py": "z = 2\n"})
    created = _op("create", "pkg/new.py", content="x = 1\n")
    replaced = _op("replace", "pkg/old.py", anchor="z = 2", replacement="z = 3")
    assert _apply(tmp_path, repo, created, replaced) == 0
    assert (repo / "pkg" / "new.py").read_text(encoding="utf-8") == "x = 1\n"
    assert (repo / "pkg" / "old.py").read_text(encoding="utf-8") == "z = 3\n"


def test_a_path_outside_the_repository_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _repo(tmp_path, {})
    assert _apply(tmp_path, repo, _op("create", "../escape.py", content="x = 1\n")) == 2
    assert not (tmp_path / "escape.py").exists()
    assert "ERR_SOURCE_APPLY_PATH_OUTSIDE" in _message(capsys)


def test_an_anchor_found_twice_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _repo(tmp_path, {"pkg/old.py": "z = 2\nz = 2\n"})
    twice = _op("replace", "pkg/old.py", anchor="z = 2", replacement="z = 3")
    assert _apply(tmp_path, repo, twice) == 2
    assert "ERR_SOURCE_APPLY_ANCHOR_COUNT" in _message(capsys)
    assert (repo / "pkg" / "old.py").read_text(encoding="utf-8") == "z = 2\nz = 2\n"


def test_a_python_file_left_unparseable_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _repo(tmp_path, {})
    assert _apply(tmp_path, repo, _op("create", "pkg/bad.py", content="def (\n")) == 2
    assert "ERR_SOURCE_APPLY_PYTHON_UNPARSEABLE" in _message(capsys)


def test_a_written_python_line_over_100_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """M28, now policy: a line a spec writes into Python stays within 100."""
    repo = _repo(tmp_path, {})
    long = "x = " + "1" * 100 + "\n"
    assert _apply(tmp_path, repo, _op("create", "pkg/long.py", content=long)) == 2
    assert "ERR_SOURCE_APPLY_LINE_TOO_LONG" in _message(capsys)


def test_an_inline_replace_that_lengthens_a_line_past_the_limit_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The fragment written is short; the line it lands in is not (D.470)."""
    line = 'value = "' + "a" * 80 + '"'
    repo = _repo(tmp_path, {"m.py": line + chr(10)})
    code = _apply(tmp_path, repo, _op("replace", "m.py", anchor="a" * 80, replacement="b" * 95))
    message = _message(capsys)
    assert code == 2, message
    assert "ERR_SOURCE_APPLY_LINE_TOO_LONG" in message, message
    assert (repo / "m.py").read_text(encoding="utf-8") == line + chr(10)


def test_an_absent_request_is_refused_by_the_policy() -> None:
    found = spine.evaluate(ApplyRequest(operations=()), "not_source_apply", POLICY, ENTRYPOINT)
    codes = [rule.code for rule in found.rules if rule.outcome == "fail"]
    assert "ERR_SOURCE_APPLY_INPUT_MISSING" in codes, found


def test_a_spec_read_from_stdin_applies(tmp_path: Path) -> None:
    """A spec reaches the repository as data piped into a fixed task, never as a program."""
    repo = _repo(tmp_path, {})
    spec = io.StringIO(_spec(_op("create", "pkg/new.py", content="x = 1\n")))
    assert main(["-"], root=repo, stdin=spec) == 0
    assert (repo / "pkg" / "new.py").read_text(encoding="utf-8") == "x = 1\n"


def _tracked(tmp_path: Path, files: dict[str, str]) -> Path:
    """A repository whose files are committed, so git tracks them (D.232)."""
    repo = _repo(tmp_path, files)
    identity = ("-c", "user.name=probe", "-c", "user.email=probe@example.invalid")
    for args in (
        ("init", "-q"),
        ("add", "--all"),
        (*identity, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "probe"),
    ):
        result = git(*args, cwd=repo)
        assert result.returncode == 0, result.stderr
    return repo


def test_a_delete_removes_a_tracked_file_and_nothing_else(tmp_path: Path) -> None:
    """D.232: a delete removes the named tracked file; every other file stays exactly as it was."""
    repo = _tracked(tmp_path, {"pkg/old.py": "z = 2\n", "pkg/kept.py": "k = 1\n"})
    assert _apply(tmp_path, repo, _op("delete", "pkg/old.py"), version="v2") == 0
    assert not (repo / "pkg" / "old.py").exists()
    assert (repo / "pkg" / "kept.py").read_text(encoding="utf-8") == "k = 1\n"


def test_an_untracked_file_is_never_deleted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.232: git cannot restore a file it never tracked, so source:apply refuses to delete it."""
    repo = _tracked(tmp_path, {"pkg/kept.py": "k = 1\n"})
    (repo / "pkg" / "scratch.py").write_text("s = 1\n", encoding="utf-8")
    assert _apply(tmp_path, repo, _op("delete", "pkg/scratch.py"), version="v2") == 2
    assert "ERR_SOURCE_APPLY_DELETE_UNTRACKED" in _message(capsys)
    assert (repo / "pkg" / "scratch.py").read_text(encoding="utf-8") == "s = 1\n"


def test_a_missing_file_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _tracked(tmp_path, {"pkg/kept.py": "k = 1\n"})
    assert _apply(tmp_path, repo, _op("delete", "pkg/absent.py"), version="v2") == 2
    assert "ERR_SOURCE_APPLY_DELETE_MISSING" in _message(capsys)


def test_a_rename_is_one_spec(tmp_path: Path) -> None:
    """D.232: the old path deleted and the new one created, together, all or nothing."""
    repo = _tracked(tmp_path, {"pkg/old.py": "z = 2\n"})
    moved = _op("create", "pkg/new.py", content="z = 2\n")
    assert _apply(tmp_path, repo, _op("delete", "pkg/old.py"), moved, version="v2") == 0
    assert not (repo / "pkg" / "old.py").exists()
    assert (repo / "pkg" / "new.py").read_text(encoding="utf-8") == "z = 2\n"


def test_a_v1_spec_never_deletes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """D.232: delete is v2; a v1 spec keeps v1's meaning, so its readers never meet a delete."""
    repo = _tracked(tmp_path, {"pkg/old.py": "z = 2\n"})
    assert _apply(tmp_path, repo, _op("delete", "pkg/old.py")) == 2
    assert "ERR_REQUEST_INVALID" in _message(capsys)
    assert (repo / "pkg" / "old.py").read_text(encoding="utf-8") == "z = 2\n"


def test_a_delete_removes_the_directories_it_empties(tmp_path: Path) -> None:
    """D.250: the directories a delete leaves empty go too, as git rm removes them."""
    repo = _tracked(tmp_path, {"pkg/deep/only.py": "o = 1\n", "kept.py": "k = 1\n"})
    assert _apply(tmp_path, repo, _op("delete", "pkg/deep/only.py"), version="v2") == 0
    assert not (repo / "pkg").exists()
    assert (repo / "kept.py").read_text(encoding="utf-8") == "k = 1\n"


def test_a_replace_already_applied_is_skipped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.277, ported from cs1090a's PI.94: a replace already applied is skipped, never repeated.

    The incident there: a spec appending after a line ran twice, and both runs wrote the entry.
    """
    repo = _repo(tmp_path, {"pkg/list.txt": "a = 1\n"})
    append = _op("replace", "pkg/list.txt", anchor="a = 1\n", replacement="a = 1\nb = 2\n")
    assert _apply(tmp_path, repo, append) == 0
    capsys.readouterr()
    assert _apply(tmp_path, repo, append) == 0
    assert "1 already applied" in _message(capsys)
    assert (repo / "pkg" / "list.txt").read_text(encoding="utf-8") == "a = 1\nb = 2\n"


def test_a_substitution_run_twice_is_already_applied(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The anchor is gone after the first run: the second reports that, rather than refusing."""
    repo = _repo(tmp_path, {"pkg/old.py": "z = 2\n"})
    replaced = _op("replace", "pkg/old.py", anchor="z = 2", replacement="z = 3")
    assert _apply(tmp_path, repo, replaced) == 0
    capsys.readouterr()
    assert _apply(tmp_path, repo, replaced) == 0
    assert "1 already applied" in _message(capsys)
    assert (repo / "pkg" / "old.py").read_text(encoding="utf-8") == "z = 3\n"


def test_a_first_run_is_never_already_applied(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """THE CONTROL: a check that called everything applied would pass every test above."""
    repo = _repo(tmp_path, {"pkg/old.py": "z = 2\n"})
    replaced = _op("replace", "pkg/old.py", anchor="z = 2", replacement="z = 3")
    assert _apply(tmp_path, repo, replaced) == 0
    assert "already applied" not in _message(capsys)


def test_a_deletion_inside_its_anchor_is_applied_never_skipped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A replacement inside its own anchor is a deletion: applied, never read as already done."""
    repo = _repo(tmp_path, {"pkg/imports.py": "import json\nimport subprocess\n"})
    deletion = _op(
        "replace",
        "pkg/imports.py",
        anchor="import json\nimport subprocess\n",
        replacement="import subprocess\n",
    )
    assert _apply(tmp_path, repo, deletion) == 0
    assert "already applied" not in _message(capsys)
    assert (repo / "pkg" / "imports.py").read_text(encoding="utf-8") == "import subprocess\n"


def test_a_delete_run_twice_is_already_applied(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Gone from disk yet still in git's index is this very deletion: twice equals once."""
    repo = _tracked(tmp_path, {"pkg/old.py": "z = 2\n"})
    delete = _op("delete", "pkg/old.py")
    assert _apply(tmp_path, repo, delete, version="v2") == 0
    capsys.readouterr()
    assert _apply(tmp_path, repo, delete, version="v2") == 0
    assert "1 already applied" in _message(capsys)


def test_a_delete_keeps_a_directory_that_still_holds_files(tmp_path: Path) -> None:
    """D.250: the walk stops at the first directory still holding anything."""
    repo = _tracked(tmp_path, {"pkg/deep/gone.py": "g = 1\n", "pkg/stay.py": "s = 1\n"})
    assert _apply(tmp_path, repo, _op("delete", "pkg/deep/gone.py"), version="v2") == 0
    assert not (repo / "pkg" / "deep").exists()
    assert (repo / "pkg" / "stay.py").read_text(encoding="utf-8") == "s = 1\n"


def test_a_delete_is_recorded_in_the_index(tmp_path: Path) -> None:
    """D.725: a deletion is in the index too, so no reader of the index meets the file again."""
    repo = _tracked(tmp_path, {"pkg/old.py": "z = 2\n", "pkg/kept.py": "k = 1\n"})
    assert _apply(tmp_path, repo, _op("delete", "pkg/old.py"), version="v2") == 0
    listed = git("ls-files", cwd=repo).stdout.split()
    assert listed == ["pkg/kept.py"], listed
    staged = git("diff", "--cached", "--name-status", cwd=repo).stdout.split()
    assert staged == ["D", "pkg/old.py"], staged


def test_a_delete_the_index_refuses_is_put_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.725: the index refusing after the file is gone puts it back: all or nothing.

    THE FAULT IS INJECTED AT THE INDEX STEP ITSELF: a held index.lock stopped the apply before
    anything was deleted, so the restore it meant to prove never ran.
    """
    import source_apply

    repo = _tracked(tmp_path, {"pkg/old.py": "z = 2\n", "pkg/kept.py": "k = 1\n"})
    monkeypatch.setattr(source_apply, "_unindex", lambda gone, base: "index not updated: held")
    assert _apply(tmp_path, repo, _op("delete", "pkg/old.py"), version="v2") != 0
    assert (repo / "pkg" / "old.py").read_text(encoding="utf-8") == "z = 2\n"
    listed = git("ls-files", cwd=repo).stdout.split()
    assert listed == ["pkg/kept.py", "pkg/old.py"], listed
