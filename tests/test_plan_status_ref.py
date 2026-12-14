# tests/test_plan_status_ref.py
"""plan:status reads the steps on the ref it reports, never the checkout it runs in (F.227)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from plan_status import ref_plan, status_on

ROOT = Path(__file__).resolve().parent.parent
EXTRA = """
[[steps]]
id = "F.999"
title = "A step only the checkout holds, never committed on the ref"
thread = "F"
depends_on = ["F.201"]
branch = "feature/release-candidate"
done_when = [
  { kind = "path", path = "contracts/mutations/f999.toml" },
]
because = { "F.201" = "a fixture dependency" }
"""


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


def _ids(root: Path) -> set[str]:
    return {step.id for step in ref_plan(root, "develop").steps}


def test_the_steps_are_read_on_the_ref_not_the_checkout(tmp_path: Path) -> None:
    """F.227: a step only the checkout's plan holds is not counted for the ref."""
    shutil.copytree(ROOT / "context", tmp_path / "context")
    _git(tmp_path, "init", "--quiet", "--initial-branch", "develop")
    _git(tmp_path, "add", "context")
    who = ("-c", "user.name=fixture", "-c", "user.email=fixture")
    _git(tmp_path, *who, "commit", "--quiet", "-m", "plan on the ref")
    committed = _ids(tmp_path)
    plan = tmp_path / "context" / "plan.toml"
    plan.write_text(plan.read_text(encoding="utf-8") + EXTRA, encoding="utf-8")
    observed = _ids(tmp_path)
    assert "F.999" not in observed, sorted(observed - committed)
    assert observed == committed, sorted(observed ^ committed)


def test_plan_status_counts_the_steps_on_its_ref(tmp_path: Path) -> None:
    """F.227: the status plan:status reports holds the ref's steps, never the checkout's extra."""
    shutil.copytree(ROOT / "context", tmp_path / "context")
    _git(tmp_path, "init", "--quiet", "--initial-branch", "develop")
    _git(tmp_path, "add", "context")
    who = ("-c", "user.name=fixture", "-c", "user.email=fixture")
    _git(tmp_path, *who, "commit", "--quiet", "-m", "plan on the ref")
    plan = tmp_path / "context" / "plan.toml"
    plan.write_text(plan.read_text(encoding="utf-8") + EXTRA, encoding="utf-8")
    reported, status = status_on(tmp_path, "develop", merged_prs=lambda: frozenset[int]())
    assert "F.999" not in status.steps, sorted(status.steps)
    assert set(status.steps) == {step.id for step in reported.steps}, sorted(status.steps)
