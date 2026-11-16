# tests/test_plan_ids_across_refs.py
"""plan:add refuses an id another pushed branch has already issued (D.330).

Sessions on other machines issue plan ids on their own branches and push them long before
they merge, so a ledger read from this checkout alone cannot see them. plan:add fetches
origin and reads the ledger at every remote-tracking ref; an id one of them holds is refused
as data, naming the ref, and an origin that cannot be fetched is refused rather than assumed
to hold nothing.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from command_outcome import CommandOutcome
from plan_edit import add

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "plan"
FILES = ("context/plan.toml", "context/plan-ids.toml", "context/plan-trace.toml")
IDENTITY = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]

SPEC = """
[[steps]]
id = "D.99"
title = "A probe step proves the editor"
thread = "D"
depends_on = ["D.22"]
done_when = [{ kind = "proof", test = "tests/t.py::test_probe" }]

[trace]
source = "SESSION"
ref = "2026-10-27 probe"
text = "a probe step added by the test"
"""


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *IDENTITY, *args], cwd=cwd, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _published(tmp_path: Path) -> Path:
    """The fixture plan committed on develop and pushed to a bare origin."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "--quiet", "--bare", "-b", "develop", str(origin))
    root = tmp_path / "work"
    for relative in FILES:
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(FIXTURE / relative, root / relative)
    _git(root, "init", "--quiet", "-b", "develop")
    _git(root, "add", "--", *FILES)
    _git(root, "commit", "--quiet", "-m", "plan")
    _git(root, "remote", "add", "origin", str(origin))
    _git(root, "push", "--quiet", "origin", "develop")
    return root


def _spec(tmp_path: Path, step: str) -> str:
    spec = tmp_path / f"{step}.toml"
    spec.write_text(SPEC.replace('"D.99"', f'"{step}"'), encoding="utf-8")
    return str(spec)


def _issued_elsewhere(tmp_path: Path, root: Path) -> None:
    """feature/elsewhere issues D.99 and is pushed; the checkout returns to develop."""
    _git(root, "switch", "--quiet", "-c", "feature/elsewhere")
    assert add([_spec(tmp_path, "D.99")], root=root) == 0
    _git(root, "commit", "--quiet", "-am", "issue D.99 on another branch")
    _git(root, "push", "--quiet", "origin", "feature/elsewhere")
    _git(root, "switch", "--quiet", "develop")


def _bytes(root: Path) -> dict[str, bytes]:
    return {relative: (root / relative).read_bytes() for relative in FILES}


def test_an_id_issued_on_another_pushed_branch_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.99, issued on a pushed branch only, is refused here, naming that branch's ref."""
    root = _published(tmp_path)
    _issued_elsewhere(tmp_path, root)
    capsys.readouterr()
    before = _bytes(root)
    assert add([_spec(tmp_path, "D.99")], root=root) == 2
    outcome = CommandOutcome.model_validate_json(capsys.readouterr().out)
    assert outcome.code == "id_issued_elsewhere", outcome
    assert "refs/remotes/origin/feature/elsewhere" in outcome.message, outcome.message
    assert _bytes(root) == before


def test_an_origin_that_cannot_be_fetched_refuses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With origin unreachable, no id is assumed free: the add is refused and nothing written."""
    root = _published(tmp_path)
    _git(root, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    before = _bytes(root)
    assert add([_spec(tmp_path, "D.99")], root=root) == 2
    outcome = CommandOutcome.model_validate_json(capsys.readouterr().out)
    assert outcome.code == "ids_unverified", outcome
    assert _bytes(root) == before


def test_an_id_free_on_every_ref_is_added(tmp_path: Path) -> None:
    """An id no ref holds is added as before, with another branch's ids fetched and read."""
    root = _published(tmp_path)
    _issued_elsewhere(tmp_path, root)
    assert add([_spec(tmp_path, "D.977")], root=root) == 0
    assert '"D.977"' in (root / FILES[1]).read_text(encoding="utf-8")
