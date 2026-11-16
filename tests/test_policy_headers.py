# tests/test_policy_headers.py
"""Every file this repository authors opens with its own path (D.351).

PORTED FROM cs1090a-recsys's policy:headers (RS.20). A file read on its own says nothing about
where it lives, and a header renamed by git mv while the comment kept the old name points
somewhere wrong. The expected text is the path git lists, so nothing is kept in sync; it may
follow a shebang within three lines; only formats with a known comment syntax are asked; and a
tree declared vendored, with its reason, is exempt unless a file in it is declared authored.

ADAPTED. The hub was not clean when this landed, so its offenders sit on a baseline that only
shrinks, as D.266's proof baseline does: a new offender is refused, and an entry that names
its path now is refused as stale. These run on scratch repositories with their own declaration.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import policy_headers
from command_outcome import CommandOutcome


def _quoted(entries: list[str]) -> str:
    return "[" + ", ".join(f'"{entry}"' for entry in entries) + "]"


def _tree(
    tmp_path: Path,
    files: dict[str, str],
    *,
    authored: list[str],
    vendored: tuple[tuple[str, str], ...] = (),
    baseline: list[str] | None = None,
) -> Path:
    """A git repository holding the files, its declaration and its header baseline."""
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)
    declared = ['contract = "authored-trees/v1"', f"authored = {_quoted(authored)}"]
    for prefix, reason in vendored:
        declared += ["", "[[vendored]]", f'prefix = "{prefix}"', f'reason = "{reason}"']
    (root / "contracts").mkdir()
    (root / "contracts" / "authored-trees.toml").write_text(
        "\n".join(declared) + "\n", encoding="utf-8"
    )
    (root / "context").mkdir()
    (root / "context" / "header-baseline.toml").write_text(
        f'contract = "header-baseline/v1"\npaths = {_quoted(baseline or [])}\n', encoding="utf-8"
    )
    for relative, text in files.items():
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text(text, encoding="utf-8")
    subprocess.run(["git", "add", "--all"], cwd=root, check=True)
    return root


def _judge(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, CommandOutcome]:
    code = policy_headers.main(root=root)
    return code, CommandOutcome.model_validate_json(capsys.readouterr().out)


def test_a_file_without_its_path_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The rule itself, naming the file that breaks it."""
    root = _tree(tmp_path, {"scripts/a.py": '"""No path here."""\n'}, authored=["scripts/"])
    code, outcome = _judge(root, capsys)
    assert code == 2, outcome
    assert "ERR_HEADERS_MISSING_PATH" in outcome.message, outcome
    assert "scripts/a.py" in outcome.message, outcome


def test_the_path_may_follow_a_shebang(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A shebang must be the first line of a script, so the path may come second."""
    text = "#!/usr/bin/env python3\n# scripts/a.py\n"
    root = _tree(tmp_path, {"scripts/a.py": text}, authored=["scripts/"])
    code, outcome = _judge(root, capsys)
    assert code == 0, outcome


def test_a_path_buried_past_the_third_line_does_not_count(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Three lines is room for a shebang and too few to bury the path."""
    text = "\n\n\n# scripts/a.py\n"
    root = _tree(tmp_path, {"scripts/a.py": text}, authored=["scripts/"])
    code, outcome = _judge(root, capsys)
    assert code == 2, outcome
    assert "ERR_HEADERS_MISSING_PATH" in outcome.message, outcome


def test_a_vendored_tree_is_exempt(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A header in a file kept upstream would conflict on every sync."""
    root = _tree(
        tmp_path,
        {"scripts/vendor/b.py": "x = 1\n"},
        authored=["scripts/"],
        vendored=(("scripts/vendor/", "kept upstream"),),
    )
    code, outcome = _judge(root, capsys)
    assert code == 0, outcome


def test_an_authored_file_inside_a_vendored_tree_is_checked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A file declared authored is ours, whatever tree it sits in."""
    root = _tree(
        tmp_path,
        {"scripts/vendor/ours.py": "x = 1\n"},
        authored=["scripts/", "scripts/vendor/ours.py"],
        vendored=(("scripts/vendor/", "kept upstream"),),
    )
    code, outcome = _judge(root, capsys)
    assert code == 2, outcome
    assert "scripts/vendor/ours.py" in outcome.message, outcome


def test_an_unknown_format_is_skipped_rather_than_guessed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """JSON has no comments, and a marker invented for an unknown format is nonsense."""
    files = {"scripts/data.json": "{}\n", "scripts/notes.md": "notes\n"}
    root = _tree(tmp_path, files, authored=["scripts/"])
    code, outcome = _judge(root, capsys)
    assert code == 0, outcome


def test_a_baselined_file_is_tolerated_but_a_new_one_is_not(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The past is listed; nothing new joins it."""
    files = {"scripts/old.py": "x = 1\n", "scripts/new.py": "y = 2\n"}
    root = _tree(tmp_path, files, authored=["scripts/"], baseline=["scripts/old.py"])
    code, outcome = _judge(root, capsys)
    assert code == 2, outcome
    assert "scripts/new.py" in outcome.message, outcome
    assert "scripts/old.py" not in outcome.message, outcome


def test_a_baseline_entry_that_names_its_path_now_is_refused_as_stale(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A fixed file leaves the baseline in the same change, so the list only shrinks."""
    files = {"scripts/old.py": "# scripts/old.py\n"}
    root = _tree(tmp_path, files, authored=["scripts/"], baseline=["scripts/old.py"])
    code, outcome = _judge(root, capsys)
    assert code == 2, outcome
    assert "ERR_HEADERS_BASELINE_STALE" in outcome.message, outcome
