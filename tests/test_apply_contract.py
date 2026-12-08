# tests/test_apply_contract.py
"""source:apply writes only the bytes it read, through no symlink, and all or nothing (D.206).

source:apply read each file, let the policy judge, then wrote with write_text: a change another
task made in between was overwritten, a symlinked directory was written through, and a write
failing part way left the files before it changed. Each proof here is one of those races.
"""

from __future__ import annotations

import errno
import json
import os
from pathlib import Path

import pytest

import source_apply
from source_apply import ApplyRequest, ApplySpec, main


def _repo(tmp_path: Path, files: dict[str, str]) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    return repo


def _replace(path: str, anchor: str, replacement: str) -> str:
    fields = {"op": "replace", "path": path, "anchor": anchor, "replacement": replacement}
    return "[[operations]]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in fields.items())


def _apply(tmp_path: Path, repo: Path, *operations: str) -> int:
    spec = tmp_path / "spec.toml"
    text = 'contract = "source-apply/v1"\n\n' + "\n".join(operations)
    spec.write_text(text, encoding="utf-8")
    return main([str(spec)], root=repo)


def test_a_file_changed_since_the_spec_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Another writer edits the file after source:apply read it: that edit is kept, not lost."""
    repo = _repo(tmp_path, {"pkg/old.py": "z = 2\n"})
    observed = source_apply.observe

    def racing(spec: ApplySpec, root: Path) -> tuple[ApplyRequest, dict[Path, str | None]]:
        found = observed(spec, root)
        (repo / "pkg" / "old.py").write_text("z = 2\nw = 9\n", encoding="utf-8")
        return found

    monkeypatch.setattr(source_apply, "observe", racing)
    code = _apply(tmp_path, repo, _replace("pkg/old.py", "z = 2", "z = 3"))
    out = capsys.readouterr().out
    assert code == 2, out
    assert (repo / "pkg" / "old.py").read_text(encoding="utf-8") == "z = 2\nw = 9\n"
    assert "ERR_SOURCE_APPLY_PRE_IMAGE_CHANGED" in out, out


def test_a_symlinked_ancestor_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A directory on the path that is a symlink is refused, even one that points inside."""
    repo = _repo(tmp_path, {"real/a.py": "z = 2\n"})
    (repo / "link").symlink_to(repo / "real", target_is_directory=True)
    code = _apply(tmp_path, repo, _replace("link/a.py", "z = 2", "z = 3"))
    out = capsys.readouterr().out
    assert code == 2, out
    assert (repo / "real" / "a.py").read_text(encoding="utf-8") == "z = 2\n"
    assert "ERR_SOURCE_APPLY_PATH_SYMLINK" in out, out


def test_a_failure_part_way_restores_every_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The second file's swap fails: the first is put back, and no staged file is left."""
    repo = _repo(tmp_path, {"a.py": "a = 1\n", "b.py": "b = 1\n"})
    swap = os.replace
    swapped: list[str] = []

    def failing(source: str | os.PathLike[str], target: str | os.PathLike[str]) -> None:
        if Path(target).resolve().is_relative_to(repo.resolve()):
            swapped.append(str(target))
            if len(swapped) == 2:
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        swap(source, target)

    monkeypatch.setattr(os, "replace", failing)
    first = _replace("a.py", "a = 1", "a = 2")
    second = _replace("b.py", "b = 1", "b = 2")
    code = _apply(tmp_path, repo, first, second)
    out = capsys.readouterr().out
    assert code == 2, out
    assert (repo / "a.py").read_text(encoding="utf-8") == "a = 1\n"
    assert (repo / "b.py").read_text(encoding="utf-8") == "b = 1\n"
    left = sorted(path.name for path in repo.iterdir() if path.is_file())
    assert left == ["a.py", "b.py"], left
