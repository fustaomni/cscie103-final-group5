# tests/test_plan_baseline_merge_base.py
"""The proof baseline is judged from where a branch left develop, never its moving tip (D.499).

D.266's baseline only shrinks, and plan:trace read develop's tip as what it held before. A
checkout behind develop then saw every entry develop had since removed as one it added, so the
main checkout was refused for D.120 and D.163, which it never touched. As D.269 does for the
problem registry, what a merge would bring is judged from the merge-base. Each proof builds a
scratch repository whose origin is itself, so develop's tip and the fork differ by one commit.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import plan_files
import plan_proofs
from gitenv import git

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "plan"
FILES = ("context/plan.toml", "context/plan-ids.toml", "context/plan-trace.toml")
IDENTITY = ("-c", "user.name=proof", "-c", "user.email=proof", "-c", "commit.gpgsign=false")
JOINED = "{} joined the proof baseline, which only shrinks"


def _run(root: Path, *args: str) -> str:
    done = git(*args, cwd=root)
    assert done.returncode == 0, (args, done.stderr)
    return str(done.stdout).strip()


def _commit(root: Path, held: tuple[str, ...]) -> str:
    """Commit the fixture plan with a baseline holding these ids; the new commit's id."""
    baseline = root / plan_proofs.BASELINE
    baseline.write_text(plan_proofs.baseline_text(held), encoding="utf-8")
    _run(root, "add", "--all")
    _run(root, *IDENTITY, "commit", "--quiet", "--allow-empty", "-m", "baseline")
    return _run(root, "rev-parse", "HEAD")


def _repo(
    tmp_path: Path,
    fork: tuple[str, ...],
    theirs: tuple[str, ...],
    ours: tuple[str, ...] | None,
) -> Path:
    """develop forks at fork, then moves to theirs; the branch holds ours, or stays at fork."""
    root = tmp_path / "repo"
    for relative in FILES:
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(FIXTURE / relative, root / relative)
    _run(root, "init", "--quiet", "--initial-branch=develop")
    start = _commit(root, fork)
    _commit(root, theirs)
    _run(root, "remote", "add", "origin", str(root))
    _run(root, "fetch", "--quiet", "origin")
    _run(root, "checkout", "--quiet", "-b", "feature/probe", start)
    if ours is not None:
        _commit(root, ours)
    return root


def _gaps(root: Path) -> list[str]:
    plan, _, _ = plan_files.load(root)
    held = plan_proofs.read_baseline(root)
    return plan_proofs.proof_gaps(plan, held, plan_proofs.previous_baseline(root))


def test_a_checkout_behind_its_base_is_not_refused_for_entries_the_base_removed(
    tmp_path: Path,
) -> None:
    """develop removed D.32 after this checkout's commit; nothing joined here."""
    root = _repo(tmp_path, ("D.12", "D.22", "D.32"), ("D.12", "D.22"), None)
    assert _gaps(root) == [], _gaps(root)


def test_an_entry_added_past_the_merge_base_is_the_only_one_refused(tmp_path: Path) -> None:
    """The branch added D.32; develop's later removal of D.22 is not the branch's doing."""
    root = _repo(tmp_path, ("D.12", "D.22"), ("D.12",), ("D.12", "D.22", "D.32"))
    assert _gaps(root) == [JOINED.format("D.32")], _gaps(root)
