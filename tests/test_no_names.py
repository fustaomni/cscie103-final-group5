# tests/test_no_names.py
"""No team member's name appears in the repository (A.25): thread titles name roles only.

A thread title's owners, the words in its closing parentheses, may hold only the role ids the
course roles define and the words that join them, so a person's name can never stand there.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import pytest

import no_names
from check_all import GATES, Toolchain, selected
from gitenv import git
from nonvacuous import nonempty

# THE NAMES GATE (A.25), driven through its real entry point on fixture repositories. MEMBER is a
# made-up name standing in for a denylisted one; no real member is named here.
GATE = ("scripts/no_names.py",)
MEMBER = "Ada Example"
TOOLCHAINS: tuple[Toolchain, ...] = ("nix", "mise")


def _repo(tmp_path: Path, text: str, *, denylist: str | None = None) -> Path:
    """A git repository tracking one README, with an untracked local denylist when given."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "README.md").write_text(text, encoding="utf-8")
    if denylist is not None:
        (root / ".names-denylist").write_text(denylist, encoding="utf-8")
    assert git("init", "-q", cwd=root).returncode == 0
    assert git("add", "README.md", cwd=root).returncode == 0
    return root


def _judged(
    root: Path, environ: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> tuple[int, str]:
    """The gate's exit code and message, driven through its real entry point."""
    code = no_names.main([], root=root, environ=environ)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_tracked_file_naming_a_member_is_refused_by_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A tracked line naming a listed member is refused by path and line, never by the name."""
    root = _repo(tmp_path, f"# notes\nowner: {MEMBER.lower()}\n", denylist=f"{MEMBER}\n")
    code, said = _judged(root, {}, capsys)
    assert code == 2, said
    assert "README.md:2 names a team member" in said
    assert MEMBER.lower() not in said.lower(), said


def test_a_repository_naming_no_member_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Role ids name no member, so a repository written in them passes the gate."""
    root = _repo(tmp_path, "# notes\nowner: data-engineer-platform\n", denylist=f"{MEMBER}\n")
    code, said = _judged(root, {}, capsys)
    assert code == 0, said


def test_an_absent_denylist_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CI with no denylist refuses: a gate with nothing to look for would pass everything."""
    root = _repo(tmp_path, "# notes\n")
    code, said = _judged(root, {"CI": "true"}, capsys)
    assert code == 2, said
    assert "the names denylist is absent in CI" in said


def test_the_names_gate_runs_in_ci() -> None:
    """The gate is in GATES, run by the hooks and by CI in every toolchain."""
    found = [spec for spec in GATES if spec.command[-1:] == GATE]
    assert len(found) == 1, found
    gate = found[0]
    assert gate.runs_in_hooks and gate.runs_in_ci, gate
    for toolchain in nonempty(TOOLCHAINS):
        ran = {spec.name for spec in selected(GATES, hooks=False, ci=True, toolchain=toolchain)}
        assert gate.name in ran, toolchain


ROOT = Path(__file__).resolve().parents[1]
ROLES = (
    "data-engineer-platform",
    "data-engineer-ingestion",
    "data-architect",
    "bi-analyst",
    "data-scientist-model",
    "data-scientist-scoring",
)
JOINERS = ("backup", "and", "each", "the", "other's", "everyone")


def _strangers(owners: str) -> list[str]:
    words = (word for word in re.split(r"[\s,]+", owners) if word)
    return [word for word in words if word not in ROLES and word not in JOINERS]


def test_every_thread_title_names_roles_only() -> None:
    """A.25: every owned thread title names roles, never a member."""
    plan = tomllib.loads((ROOT / "context" / "plan.toml").read_text(encoding="utf-8"))
    owned = [thread for thread in plan["threads"] if "(" in thread["title"]]
    for thread in nonempty(owned):
        owners = thread["title"].rsplit("(", 1)[1].rstrip(")")
        assert _strangers(owners) == [], (thread["id"], thread["title"])
